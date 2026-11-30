"""Build DUT C sources into a Tier A DLL, check the DUT interface and always write a build record (gap G1).

One set of rules for every DUT build: the three example targets of ``tools/build_dut_dll.ps1`` and team
firmware attached through the CLI or the UI all go through :func:`build_dut`.

Rules
-----
* MSVC x64 is found with vswhere: Visual Studio 2022 (any edition, or the Build Tools) with the C++ x64 tools,
  else a newer one with those tools; the environment variable ``BMS_VCVARS64`` (full path of ``vcvars64.bat``)
  overrides the search. No compiler gives the status ``toolchain_missing``.
* Before building, ``build_record.json``, ``build.log`` and the previous ``<name>.dll`` / ``.lib`` / ``.exp`` in
  the output folder are deleted, and so is the DLL the previous record of that folder names when it has another
  name, so a failed build never leaves an old DLL behind. A DLL that another process still holds is moved aside
  (``<name>.dll.stale-<ms>``); if even that fails for this build's own DLL, the build stops as ``build_failed``
  and the record says why.
* Every source is compiled with the platform flags ``/nologo /W4 /WX /TC /O2 /fp:precise`` plus ``/FI <interface
  header>``. A definition of the entry whose signature differs from the contract then fails to compile (C4028
  and the like become errors under /WX). When the build fails, the sources are compiled once more without
  ``/FI``: if they compile on their own, the failure is the interface (``interface_failed``), otherwise it is
  the code (``build_failed``). The v2 entry is always built with the platform interface header
  (``interface_header=None`` is refused for it).
* A warning pragma in the sources (``#pragma warning(disable: 4028)``, ``push, 0``, ``suppress``, or the
  ``__pragma`` / ``_Pragma`` operators) could hide that diagnostic, so after the /W4 /WX compile every source is
  checked once more by an interface probe that does not depend on pragmas: it is preprocessed with the interface
  header force-included, every warning pragma is removed from the preprocessed text, and the text is compiled
  with the declaration-conflict warnings (C4026 C4028 C4029 C4030 C4031 C4211 C4273) as errors. A conflict on the
  entry (on the lines of its definition or declarations in the preprocessed text, so a definition written through a
  macro counts too) is ``interface_failed``; a conflict on another function is only noted in the record.
* The entry must be defined in prototype form. An old-style (K&R) definition, with an identifier list (or empty
  parentheses) and the parameter types declared after the ')', is not checked against the interface header: MSVC
  reports no C4028 for it, only C4131 (level 4; C4026 for empty parentheses), which a pragma switches off. So an
  old-style definition of the entry is ``interface_failed`` whatever pragmas the sources hold: the interface probe
  looks for it in the preprocessed text (:func:`find_symbol_uses`, key ``old_style``) and also compiles with C4131
  raised to level 1 and made an error. A failed /W4 /WX compile is classified the same way: C4131 on the entry, or
  an old-style definition of the entry in the preprocessed text, comes before the other checks.
* A header in the include or source folders that carries the include guard of the interface header but
  differs from it in code (comments and blank space do not count) is ``interface_failed``: the force-included
  platform header would silently replace it.
* The objects must define the entry with external linkage (read from the COFF symbol tables), the DLL is
  linked with the .def file and ``/Brepro`` (same sources and flags give the same SHA-256) and must export the
  entry (read from the PE export table). Otherwise ``interface_failed``; so is a symbol the .def file lists that
  no source defines.
* ``build_record.json`` is always written: status, compiler, flags, SHA-256 of every source, of every header in
  the include folders and of every non-system header the compiler opened, of the interface header, the .def
  file and the DLL, the log tail, a one-line English reason and the suggested verdict reason code. After a
  successful build the record is written first and the DLL is then moved into place.
* Firmware that keeps state of its own is built and run too (decision of the team lead, 2026-11-13). The block
  ``internal_state`` of the record lists every variable the objects keep in writable memory (file scope and
  block-scope static; read from the COFF section flags, see :func:`mutable_objects`). When the sources define
  the optional reset entry ``void bms_dut_reset_v2(void)`` (``dut/interface/bms_dut_v2_reset.h``), the DLL
  exports it; a reset entry in another form is ``interface_failed``. :func:`internal_state_note` words the note
  that every result of such firmware carries.
* A DUT can take in and hand out more than the judged signals through three more optional entries
  (:data:`OPTIONAL_ENTRIES`): ``bms_dut_command_v2`` (what reaches the pack from outside: requests of a system
  controller, a button, a charger, a heartbeat), ``bms_dut_telemetry_v2`` (what the firmware has measured or read)
  and ``bms_dut_report_v2`` (what the firmware sends out). The record names each in a block of its own
  (``command``, ``telemetry``, ``report``); a definition in another form is ``interface_failed``.
* A simulation part with a bus between a host MCU and its IC can define the optional fault entry
  ``bms_dut_bus_lost_v2`` (``dut/interface/bms_dut_v2_bus.h``, :data:`FAULT_ENTRIES`), with which the platform takes
  the bus away during a run. It is no entry of the firmware, so it has a table of its own. An export file written
  for the build lists it after the optional entries, and the record names it in the block ``bus``, which only the
  record of a DLL that exports it has.
* A DUT with an optional entry is linked with an export file written for that build (``<name>.def`` in the output
  folder: the step entry and the optional entries the sources define); a DUT without one keeps the platform's
  ``tools/bms_dut_v2.def``.
* The build of firmware with a drafted adapter (``bms_core.adapter_ai``) names the folder of the firmware's own
  files (``warn_only``; decision of the lead, 2026-11-24). That firmware was written for an MCU compiler and is
  under test as it is, so a source under that folder is compiled with the same flags without ``/WX``: its warnings
  are counted (block ``warn_only`` of the record: in all, per file and per code) and do not stop the build.
  Everything else stays as above. Every other source (the drafted files, a platform part) is compiled with ``/WX``.
  A warning that the compile of a firmware source reports in a file outside that folder (a drafted header) stops
  the build. A warning that says the entry is defined in the old style or contradicts the interface header is
  ``interface_failed`` whatever file defines the entry, and the interface probe reads every source. No other build
  has this rule: neither the command line of this module nor a DUT descriptor can ask for it.

MSVC on this laptop prints Korean messages (no English language pack), so the one-line reason is rebuilt in
English from the diagnostic code (``C1083``, ``C4028``, ``LNK2019`` ...); ``build.log`` keeps the compiler's own
text.

Reason codes for verdicts (``CheckResult.reason_code``): a DUT build or interface problem is INCONCLUSIVE, never a
FAIL and never a PASS. ``build_failed`` and ``toolchain_missing`` -> DUT_BUILD_FAILED (DUT_MISSING_SOURCE when a
source file or include folder does not exist), ``interface_failed`` -> DUT_INTERFACE, a DLL that does not match
its build record, or whose recorded sources or headers changed after the build -> DUT_RECORD_MISMATCH (see
:func:`verify_build_record`).

Command line (``tools/build_dut_dll.ps1`` uses ``build``)::

    python -m bms_core.dut_build build --source a.c [--source b.c] [--include DIR] --out DIR [--name bms_dut_v2]
        [--entry bms_dut_step_v2] [--interface-header H|none] [--def F|none] [--flags "/O2 /fp:precise"]
        [--unit-test test.c --unit-test-exe tests.exe]
    python -m bms_core.dut_build describe <folder> [--entry bms_dut_step_v2]
    python -m bms_core.dut_build verify <dll>

Exit codes: 0 = built / verified; 1 = the unit test of ``--unit-test`` failed; 2 = usage error (bad arguments, an
output path that is not a folder); 3 = DUT build or interface problem (build_failed, interface_failed,
toolchain_missing, record mismatch).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import posixpath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional, Sequence, Union

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INTERFACE_HEADER = ROOT / "dut" / "interface" / "bms_dut_v2.h"
DEFAULT_DEF_FILE = ROOT / "tools" / "bms_dut_v2.def"
DEFAULT_NAME = "bms_dut_v2"
DEFAULT_ENTRY = "bms_dut_step_v2"
DEFAULT_OPT_FLAGS = ("/O2", "/fp:precise")
PLATFORM_FLAGS = ("/W4", "/WX", "/TC")
RECORD_NAME = "build_record.json"
LOG_NAME = "build.log"
RECORD_SCHEMA = "bms_sils.dut_build_record/1"
BUILDER_VERSION = "1.6.0"           # 1.1.0 (2026-11-09): pragma-proof interface probe, record "interface_probe";
#                                     1.2.0 (2026-11-09): an old-style (K&R) definition of the entry is interface_failed;
#                                     1.3.0 (2026-11-13): record "internal_state" (the variables that keep state between
#                                     calls, read from the object files) and the optional reset entry bms_dut_reset_v2
#                                     1.4.0 (2026-11-13): the optional telemetry entry bms_dut_telemetry_v2, record
#                                     "telemetry"
#                                     1.5.0 (2026-11-13): the optional entries bms_dut_command_v2 and bms_dut_report_v2,
#                                     records "command" and "report"; the export file of a DUT with an optional
#                                     entry is written per build
#                                     1.6.0 (2026-11-24): the firmware's own files of an adapter build are compiled
#                                     without /WX and their warnings are counted, record "warn_only"; every other
#                                     build is what it was (same flags, same bytes, same record keys)
#                                     (lead/demo-next: two branches both named their builder 1.6.0, the lines above and
#                                     below; the one that reaches main second has to take the next number)
#                                     1.6.0 (2026-11-24): the optional fault entry bms_dut_bus_lost_v2 of a simulation
#                                     part (FAULT_ENTRIES), exported like an optional entry, record "bus"
RESET_ENTRY = "bms_dut_reset_v2"    # optional: firmware with internal state defines it (dut/interface/bms_dut_v2_reset.h)
RESET_HEADER = ROOT / "dut" / "interface" / "bms_dut_v2_reset.h"
TELEMETRY_ENTRY = "bms_dut_telemetry_v2"    # optional: what the firmware has (dut/interface/bms_dut_v2_telemetry.h)
TELEMETRY_HEADER = ROOT / "dut" / "interface" / "bms_dut_v2_telemetry.h"
#: the eight values of the telemetry entry, in the order of the BMS_DUT_V2_TLM_* indices of the header
TELEMETRY_NAMES = ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c", "soc_pct", "status",
                   "supply_hold", "spare")
COMMAND_ENTRY = "bms_dut_command_v2"        # optional: what reaches the pack from outside (bms_dut_v2_command.h)
COMMAND_HEADER = ROOT / "dut" / "interface" / "bms_dut_v2_command.h"
#: the sixteen values of the command entry, in the order of the BMS_DUT_V2_CMD_* indices of the header
COMMAND_NAMES = ("charge_request", "discharge_request", "shutdown_request", "charger_present", "button", "fault_reset",
                 "heartbeat", "heater_request", "fan_request", "balancing_request", "spare_10", "spare_11", "spare_12",
                 "spare_13", "spare_14", "spare_15")
#: what a scenario that sets no command gives the DUT: a pack that runs on its own (BMS_DUT_V2_CMD_DEFAULTS; None =
#: the slot has no value)
COMMAND_DEFAULTS = (1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, None, None, None, None, None, None)
REPORT_ENTRY = "bms_dut_report_v2"          # optional: what the firmware sends out (bms_dut_v2_report.h)
REPORT_HEADER = ROOT / "dut" / "interface" / "bms_dut_v2_report.h"
#: the sixteen values of the report entry, in the order of the BMS_DUT_V2_RPT_* indices of the header
REPORT_NAMES = ("charge_voltage_v", "charge_current_a", "charge_limit_a", "discharge_limit_a", "alive_counter", "fault_pin",
                "power_mode", "heater_drive", "fan_drive", "balancing_active", "spare_10", "spare_11", "spare_12", "spare_13",
                "spare_14", "spare_15")
_ARRAY_OF = r"\s*(?:\*\s*(?:const\s+)?[A-Za-z_]\w*|[A-Za-z_]\w*\s*\[[^\]]*\])\s*"
#: the optional entries of the v2 interface, in the order an export file lists them: symbol, header, the form the
#: definition must have (text and pattern with %s for the symbol), and the value names the record block lists
OPTIONAL_ENTRIES = {
    "reset": {"symbol": RESET_ENTRY, "header": RESET_HEADER, "form": f"void {RESET_ENTRY}(void)",
              "pattern": r"void\s+%s\s*\(\s*void\s*\)\s*\{", "values": None},
    "command": {"symbol": COMMAND_ENTRY, "header": COMMAND_HEADER,
                "form": f"void {COMMAND_ENTRY}(const float commands[{len(COMMAND_NAMES)}])",
                "pattern": r"void\s+%s\s*\(\s*const\s+float" + _ARRAY_OF + r"\)\s*\{", "values": COMMAND_NAMES},
    "telemetry": {"symbol": TELEMETRY_ENTRY, "header": TELEMETRY_HEADER,
                  "form": f"void {TELEMETRY_ENTRY}(float values[{len(TELEMETRY_NAMES)}])",
                  "pattern": r"void\s+%s\s*\(\s*float" + _ARRAY_OF + r"\)\s*\{", "values": TELEMETRY_NAMES},
    "report": {"symbol": REPORT_ENTRY, "header": REPORT_HEADER,
               "form": f"void {REPORT_ENTRY}(float values[{len(REPORT_NAMES)}])",
               "pattern": r"void\s+%s\s*\(\s*float" + _ARRAY_OF + r"\)\s*\{", "values": REPORT_NAMES},
}
BUS_ENTRY = "bms_dut_bus_lost_v2"           # optional, of a simulation part with a bus (bms_dut_v2_bus.h)
BUS_HEADER = ROOT / "dut" / "interface" / "bms_dut_v2_bus.h"
#: the optional fault entries of the v2 interface: a fault of the simulation that the platform switches during a run.
#: A simulation part defines one (the platform's virtual gauge defines the bus entry), never the firmware under test,
#: so they are not among OPTIONAL_ENTRIES. An export file lists them after the optional entries, and the record names
#: an exported one in the block of its key ("bus": {"entry": ...})
FAULT_ENTRIES = {
    "bus": {"symbol": BUS_ENTRY, "header": BUS_HEADER, "form": f"void {BUS_ENTRY}(int32_t lost)",
            "pattern": r"void\s+%s\s*\(\s*int32_t\s+[A-Za-z_]\w*\s*\)\s*\{"},
}
ENV_VCVARS = "BMS_VCVARS64"
VC_COMPONENT = "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"
TOOL_TIMEOUT_S = 300

STATUS_OK = "ok"
STATUS_BUILD_FAILED = "build_failed"
STATUS_INTERFACE_FAILED = "interface_failed"
STATUS_TOOLCHAIN_MISSING = "toolchain_missing"
STATUSES = (STATUS_OK, STATUS_BUILD_FAILED, STATUS_INTERFACE_FAILED, STATUS_TOOLCHAIN_MISSING)

# verdict reason codes (bms_core.oracle CheckResult.reason_code) for DUT build and interface problems
DUT_BUILD_FAILED = "DUT_BUILD_FAILED"
DUT_INTERFACE = "DUT_INTERFACE"
DUT_MISSING_SOURCE = "DUT_MISSING_SOURCE"
DUT_RECORD_MISMATCH = "DUT_RECORD_MISMATCH"
# a built and loaded DUT whose call did not complete: it ended the worker process that ran it (exit, abort, a fatal
# crash) or did not return within the time limit (bms_core/harness_a/worker.py); not a build status
DUT_RUNTIME = "DUT_RUNTIME"
REASON_CODE_BY_STATUS ={STATUS_OK: None, STATUS_BUILD_FAILED: DUT_BUILD_FAILED,
                         STATUS_INTERFACE_FAILED: DUT_INTERFACE, STATUS_TOOLCHAIN_MISSING: DUT_BUILD_FAILED}

# compiler flags a caller may not pass: they would undo or bypass the platform rules
_FORBIDDEN_FLAG_PREFIXES = ("/W", "-W", "/w", "-w", "/T", "-T", "/FI", "-FI", "/Fe", "-Fe", "/Fo", "-Fo", "/Fd", "-Fd",
                            "/link", "-link", "/LD", "-LD", "/LN", "-LN", "/Zs", "-Zs", "/showIncludes", "-showIncludes",
                            "/clr", "-clr", "@")
_FORBIDDEN_FLAGS = {"/c", "-c", "/E", "-E", "/EP", "-EP", "/P", "-P"}

PE_MACHINES = {0x8664: "x64", 0x014C: "x86", 0xAA64: "arm64", 0x01C4: "arm"}
PE_MACHINE_X64 = 0x8664


# ---------------------------------------------------------------------------------------------- result
@dataclass
class BuildResult:
    """Outcome of :func:`build_dut`. ``record`` is exactly what ``record_path`` holds."""
    status: str                 # "ok" | "build_failed" | "interface_failed" | "toolchain_missing"
    dll: Optional[Path]         # set only when status == "ok"
    record_path: Path           # <out_dir>/build_record.json, always written
    record: dict
    log_tail: str
    reason: str                 # one English line for reports

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK

    @property
    def reason_code(self) -> Optional[str]:
        """Suggested verdict reason code (None when ok): DUT_BUILD_FAILED, DUT_INTERFACE or DUT_MISSING_SOURCE."""
        return self.record.get("reason_code", REASON_CODE_BY_STATUS.get(self.status))


# ---------------------------------------------------------------------------------------------- helpers
def _posix(p: Union[str, Path, None]) -> Optional[str]:
    return None if p is None else Path(p).as_posix()


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha256_file(p: Path) -> Optional[str]:
    try:
        return _sha256_bytes(Path(p).read_bytes())
    except OSError:
        return None


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def descriptor_sha256(descriptor: dict) -> str:
    """SHA-256 of the canonical JSON (sorted keys, no spaces, UTF-8) of what a descriptor asks to build: its entry,
    sources and include_dirs, in the given order. The name is a label and does not count. :func:`build_dut` and
    :func:`describe_folder` both use it, so a build of a proposal carries the proposal's hash."""
    return _sha256_bytes(_canonical({k: descriptor.get(k) for k in ("entry", "sources", "include_dirs")}))


def _decode(b: bytes) -> str:
    """Tool output: UTF-8 if it is valid UTF-8, else the Windows ANSI code page (cp949 on the demo laptop)."""
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return b.decode("mbcs", errors="replace")
        except LookupError:          # not Windows
            return b.decode("latin-1")


def _write_json_atomic(path: Path, obj) -> None:
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _try_unlink(p: Path) -> bool:
    try:
        p.unlink()
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve() or (a.exists() and b.exists() and os.path.samefile(a, b))
    except OSError:
        return False


def _env_get(env: dict, key: str) -> Optional[str]:
    for k, v in env.items():
        if k.upper() == key.upper():
            return v
    return None


def _one_line(text: str, limit: int = 400) -> str:
    s = " ".join(str(text).split())
    return s if len(s) <= limit else s[: limit - 3] + "..."


# ---------------------------------------------------------------------------------------------- toolchain
class ToolchainMissing(Exception):
    """MSVC x64 is not available; the message says what was searched."""


@dataclass
class Toolchain:
    vcvars: Path
    cl: Path
    version: str
    found_by: str
    env: dict = field(repr=False, default_factory=dict)

    def system_include_dirs(self) -> list[str]:
        return [os.path.normcase(os.path.normpath(p)) for p in (_env_get(self.env, "INCLUDE") or "").split(";") if p.strip()]

    def describe(self) -> dict:
        return {"path": _posix(self.cl), "version": self.version, "name": f"MSVC cl {self.version} (x64)",
                "vcvars": _posix(self.vcvars), "found_by": self.found_by,
                "toolset": _env_get(self.env, "VCToolsVersion"),
                "windows_sdk": (_env_get(self.env, "WindowsSDKVersion") or "").rstrip("\\") or None,
                "target_arch": _env_get(self.env, "VSCMD_ARG_TGT_ARCH")}


_TOOLCHAINS: dict[str, Toolchain] = {}


def _find_vswhere() -> Optional[Path]:
    for var in ("ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(var)
        if base:
            p = Path(base) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
            if p.is_file():
                return p
    w = shutil.which("vswhere")
    return Path(w) if w else None


def find_vcvars() -> tuple[Optional[Path], str]:
    """(path of vcvars64.bat or None, how it was found or why it was not).

    BMS_VCVARS64 overrides the search. Otherwise vswhere picks the newest Visual Studio 2022 (version 17) with the
    C++ x64 tools, the toolchain the shipped DLLs and their SHA-256 come from, and any newer edition with those
    tools when there is no 2022.
    """
    override = os.environ.get(ENV_VCVARS, "").strip().strip('"')
    if override:
        p = Path(override)
        if p.is_file():
            return p, f"{ENV_VCVARS}={p}"
        return None, f"{ENV_VCVARS} is set to {p}, which does not exist"
    vswhere = _find_vswhere()
    if vswhere is None:
        return None, "vswhere.exe was not found (the Visual Studio Installer is not installed)"
    paths: list[str] = []
    for version in (["-version", "[17.0,18.0)"], []):
        try:
            r = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires", VC_COMPONENT, *version,
                                "-property", "installationPath", "-nologo"], capture_output=True, timeout=120)
        except (OSError, subprocess.SubprocessError) as e:
            return None, f"vswhere.exe could not be run: {e}"
        paths = [ln.strip() for ln in _decode(r.stdout).splitlines() if ln.strip()] if r.returncode == 0 else []
        if paths:
            break
    if not paths:
        return None, (f"vswhere found no Visual Studio installation with the C++ x64 build tools "
                      f"(component {VC_COMPONENT})")
    vcvars = Path(paths[0]) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
    if not vcvars.is_file():
        return None, f"vswhere names {paths[0]}, but {vcvars} does not exist"
    return vcvars, f"vswhere: {paths[0]}"


def get_toolchain(refresh: bool = False) -> Toolchain:
    """The MSVC x64 toolchain (environment of vcvars64.bat, cached per process). Raises ToolchainMissing."""
    vcvars, how = find_vcvars()
    if vcvars is None:
        raise ToolchainMissing(how)
    key = os.path.normcase(str(vcvars))
    if not refresh and key in _TOOLCHAINS:
        return _TOOLCHAINS[key]
    # cmd /u writes the output of the internal 'set' as UTF-16, independent of the console code page
    cmd = f'cmd.exe /d /u /s /c ""{vcvars}" >nul 2>&1 && set"'
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=TOOL_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as e:
        raise ToolchainMissing(f"{vcvars} could not be run: {e}") from e
    env: dict = {}
    for line in r.stdout.decode("utf-16-le", errors="replace").splitlines():
        k, sep, v = line.partition("=")
        if sep and k and not k.startswith("="):
            env[k] = v
    path = _env_get(env, "PATH")
    cl = shutil.which("cl", path=path) if (r.returncode == 0 and path) else None
    if not cl:
        raise ToolchainMissing(f"{vcvars} did not put cl.exe on PATH (exit {r.returncode})")
    arch = (_env_get(env, "VSCMD_ARG_TGT_ARCH") or "x64").lower()
    if arch != "x64":
        raise ToolchainMissing(f"{vcvars} set up the {arch} compiler; the Tier A harness needs x64")
    version = "unknown"
    try:
        b = subprocess.run([cl], capture_output=True, env=env, timeout=120)
        m = re.search(r"(\d{2}\.\d{2}\.\d{4,6}(?:\.\d+)?)", _decode(b.stdout + b.stderr))
        version = m.group(1) if m else "unknown"
    except (OSError, subprocess.SubprocessError):
        pass
    tc = Toolchain(vcvars=Path(vcvars), cl=Path(cl), version=version, found_by=how, env=env)
    _TOOLCHAINS[key] = tc
    return tc


def _run(args: Sequence, cwd: Path, env: dict, timeout: int = TOOL_TIMEOUT_S) -> tuple[int, str]:
    args = [str(a) for a in args]
    try:
        p = subprocess.run(args, cwd=str(cwd), env=env, capture_output=True, timeout=timeout)
        return p.returncode, _decode(p.stdout) + _decode(p.stderr)
    except subprocess.TimeoutExpired:
        return -1, f"timed out after {timeout} s: {Path(args[0]).name}"
    except OSError as e:
        return -1, f"could not start {args[0]}: {e}"


# ---------------------------------------------------------------------------------------------- diagnostics
@dataclass
class Diagnostic:
    file: str
    line: Optional[int]
    severity: str               # "fatal error" | "error" | "warning"
    code: str                   # C1083, C4028, LNK2019, D8021 ...
    message: str                # the tool's own (possibly localized) text
    raw: str


_DIAG_RE = re.compile(r"(?P<sev>fatal error|error|warning)\s+(?P<code>(?:C|D|LNK|CVT)\d{4})\s*:\s*(?P<msg>.*)$")
_FILE_LINE_RE = re.compile(r"^(?P<file>.*?)\((?P<line>\d+)(?:,\d+)?\)$")
_INCLUDE_NOTE_RE = re.compile(r"^(?P<prefix>[^\\/]+?):\s+(?P<path>(?:[A-Za-z]:[\\/]|\\\\).+?)\s*$")

# English text per diagnostic code (MSVC keeps the code and the words error/warning in English, but the message is
# localized). {q} = the first quoted name of the message, {n} = its first number, {syms} = the symbols it names.
_DIAG_TEXT = {
    "C1004": "unexpected end of file",
    "C1083": "cannot open include file {q}",
    "C2059": "syntax error",
    "C2061": "syntax error: identifier {q}",
    "C2065": "{q}: undeclared identifier",
    "C2084": "function {q} already has a body",
    "C2143": "syntax error",
    "C2146": "syntax error",
    "C2220": "warning treated as error",
    "C2371": "{q}: redefinition; different basic types",
    "C2373": "{q}: redefinition; different type modifiers",
    "C2375": "{q}: redefinition; different linkage",
    "C2440": "cannot convert between incompatible types",
    "C2449": "found '{' at file scope (missing function header?)",
    "C4005": "{q}: macro redefinition",
    "C4013": "{q} undefined; assuming extern returning int",
    "C4018": "signed/unsigned mismatch",
    "C4026": "function declared with formal parameter list, defined without one",
    "C4028": "formal parameter {n} different from declaration",
    "C4029": "declared formal parameter list different from definition",
    "C4030": "first formal parameter list longer than the second list",
    "C4031": "second formal parameter list longer than the first list",
    "C4047": "{q}: different levels of indirection",
    "C4057": "{q}: indirection to slightly different base types",
    "C4100": "{q}: unreferenced formal parameter",
    "C4101": "{q}: unreferenced local variable",
    "C4127": "conditional expression is constant",
    "C4131": "{q}: uses old-style declarator",
    "C4133": "{q}: incompatible types",
    "C4142": "benign redefinition of type",
    "C4189": "{q}: local variable is initialized but not referenced",
    "C4200": "nonstandard extension used: zero-sized array in struct/union",
    "C4201": "nonstandard extension used: nameless struct/union",
    "C4204": "nonstandard extension used: non-constant aggregate initializer",
    "C4211": "nonstandard extension used: redefined extern to static",
    "C4242": "conversion, possible loss of data",
    "C4244": "conversion, possible loss of data",
    "C4245": "conversion, signed/unsigned mismatch",
    "C4267": "conversion from size_t, possible loss of data",
    "C4273": "{q}: inconsistent DLL linkage",
    "C4305": "truncation (for example from double to float)",
    "C4389": "signed/unsigned mismatch",
    "C4456": "declaration of {q} hides a previous local declaration",
    "C4457": "declaration of {q} hides a function parameter",
    "C4459": "declaration of {q} hides a global declaration",
    "C4701": "potentially uninitialized local variable {q} used",
    "C4703": "potentially uninitialized local pointer variable {q} used",
    "C4706": "assignment within conditional expression",
    "C4715": "{q}: not all control paths return a value",
    "C4996": "{q}: deprecated or unsafe function",
    "D8021": "invalid command-line argument",
    "LNK1104": "cannot open file {q}",
    "LNK1120": "unresolved externals",
    "LNK1169": "one or more multiply defined symbols found",
    "LNK2001": "unresolved external symbol {syms}",
    "LNK2005": "symbol already defined in another object {syms}",
    "LNK2019": "unresolved external symbol {syms}",
}
_LNK_STOPWORDS = {"unresolved", "external", "symbol", "referenced", "in", "function", "already", "defined", "obj",
                  "cannot", "open", "file", "error", "fatal", "warning", "the", "of", "lib", "def", "exp", "dll"}
# codes that report a definition contradicting a declaration of the same function (types, count, linkage, convention;
# C4026: declared with parameters, defined with '()' or '(void)')
_ENTRY_CONFLICT_CODES = {"C2371", "C2373", "C2375", "C4026", "C4028", "C4029", "C4030", "C4031", "C4211", "C4273"}
# the code that reports an old-style (K&R) definition with an identifier list: 'uses old-style declarator' (level 4)
_OLD_STYLE_CODES = {"C4131"}
#: Warnings in the firmware's own files of an adapter build (``warn_only``) that a person reads before the others:
#: the compiler guessed a declaration or a type (a call of a function that no header declares, arguments that do not
#: fit the declaration, an int where a pointer is meant), a pointer does not fit an integer of the PC (64 bits, where
#: the MCU has 32), or a value is used before it is set. Such a warning can change what the firmware does on the PC,
#: or shows a stand-in that declares less than the firmware calls. They are counted like every other warning.
WARNINGS_TO_READ_FIRST = ("C4013", "C4020", "C4021", "C4024", "C4047", "C4133", "C4311", "C4312", "C4700", "C4715", "C4716")


def parse_diagnostics(text: str) -> list[Diagnostic]:
    out = []
    for raw in text.splitlines():
        m = _DIAG_RE.search(raw)
        if not m:
            continue
        prefix = raw[: m.start()].strip().rstrip(":").strip()
        fm = _FILE_LINE_RE.match(prefix)
        file, line = (fm.group("file"), int(fm.group("line"))) if fm else (prefix, None)
        out.append(Diagnostic(file=file, line=line, severity=m.group("sev"), code=m.group("code"),
                              message=m.group("msg").strip(), raw=raw.strip()))
    return out


def english_diagnostic(d: Diagnostic, warnings_are_errors: bool = True, *, names: Optional[Sequence[str]] = None,
                       where: Optional[str] = None) -> str:
    """One English line for a compiler or linker diagnostic, whatever the tool's language. ``names`` replaces the
    symbol names read from the message (the Korean linker text runs two names together); ``where`` replaces the
    file name shown."""
    if where is None:
        where = Path(d.file).name if d.file and d.file.upper() not in ("CL", "LINK") else (d.file or "")
    if d.line is not None:
        where = f"{where}({d.line})"
    sev = f"{d.severity} {d.code}" + (" (treated as error)" if d.severity == "warning" and warnings_are_errors else "")
    q = re.search(r"'([^']+)'", d.message)
    n = re.search(r"(?<![\w.])(\d+)(?!\d)", d.message, re.ASCII)
    syms = list(names) if names else [t for t in re.findall(r"[A-Za-z_][A-Za-z0-9_@$?]{2,}", d.message)
                                      if t.lower() not in _LNK_STOPWORDS]
    tmpl = _DIAG_TEXT.get(d.code)
    if tmpl:
        text = (tmpl.replace("{q}", f"'{q.group(1)}'" if q else "").replace("{n}", n.group(1) if n else "")
                .replace("{syms}", ", ".join(dict.fromkeys(syms))))
        text = " ".join(text.split()).strip(" :")
    else:
        text = ((f"'{q.group(1)}' " if q else "") + "(the compiler's message is in build.log)").strip()
    return _one_line(f"{where + ': ' if where else ''}{sev}: {text}", 300)


def _first_problem(diags: Iterable[Diagnostic]) -> Optional[Diagnostic]:
    diags = list(diags)
    # C2220 only announces that warnings are errors, LNK1120 only counts unresolved symbols: report the cause
    real = [d for d in diags if d.code not in ("C2220", "LNK1120")]
    return (real or diags or [None])[0]


# ---------------------------------------------------------------------------------------------- C source scanning
def _blank(s: str) -> str:
    return re.sub(r"[^\n]", " ", s)


def _normalise_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _texts_with_included_sources(sources, include_dirs) -> list:
    """The text of every source without its comments, and of every .c file a source includes by name (the data flash
    file of a virtual gauge includes virtual_gauge.c, bms_core.gauge_gg): looked for next to the source and then in
    the include folders. A file that cannot be read is left out."""
    texts = []
    for src in sources:
        try:
            raw = Path(src).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        texts.append(strip_c_comments(raw))
        named = re.findall(r'^[ \t]*#[ \t]*include[ \t]*"([^"\n]+\.[cC])"', strip_c_comments(raw, keep_literals=True), flags=re.M)
        for name in named:
            for folder in (Path(src).parent, *[Path(d) for d in include_dirs]):
                try:
                    texts.append(strip_c_comments((folder / name).read_text(encoding="utf-8", errors="replace")))
                except OSError:
                    continue
                break
    return texts


def fault_entries_defined(sources, include_dirs=()) -> list:
    """The keys of FAULT_ENTRIES whose entry the sources define in the form of its header, read from their text and
    from the .c files they include by name. It is what a caller without a built DLL can know (the page of a run that
    offers a fault switch); a build says it in its record, in the block of the key, once the DLL exports the entry."""
    texts = _texts_with_included_sources(sources, include_dirs)
    return [key for key, entry in FAULT_ENTRIES.items()
            if any(re.search(r"(?<![A-Za-z0-9_])" + entry["pattern"] % entry["symbol"], text) for text in texts)]


def strip_c_comments(text: str, *, keep_literals: bool = False) -> str:
    """Replace comments (and, unless keep_literals, string and character literals) by blanks; newlines stay."""
    text = _normalise_newlines(text)
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            j = i + 2
            while j < n and not (text[j] == "\n" and text[j - 1] != "\\"):
                j += 1
            out.append(_blank(text[i:j]))
            i = j
        elif c == "/" and nxt == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(_blank(text[i:j]))
            i = j
        elif c in "\"'":
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            j = min(j + 1, n) if j < n and text[j] == c else min(j, n)
            out.append(text[i:j] if keep_literals else _blank(text[i:j]))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _without_preprocessor(clean: str) -> str:
    """Blank preprocessor directives (with their continuation lines) and the dead branch of '#if 0'."""
    lines = clean.split("\n")
    out: list[str] = []
    skip = 0
    i = 0
    while i < len(lines):
        if lines[i].lstrip().startswith("#"):
            j = i
            directive = lines[i]
            while lines[j].rstrip().endswith("\\") and j + 1 < len(lines):
                j += 1
                directive += " " + lines[j]
            d = " ".join(directive.strip()[1:].split())
            kw = (re.match(r"(\w+)", d) or [""])[0]
            zero = re.fullmatch(r"(?:if|elif)\s*\(?\s*0\s*\)?", d) is not None
            if skip:
                if kw in ("if", "ifdef", "ifndef"):
                    skip += 1
                elif kw == "endif":
                    skip -= 1
                elif skip == 1 and (kw == "else" or (kw == "elif" and not zero)):
                    skip = 0
            elif kw == "if" and zero:
                skip = 1
            out.extend([""] * (j - i + 1))
            i = j + 1
            continue
        out.append("" if skip else lines[i])
        i += 1
    return "\n".join(out)


# words that cannot be parameter names: '(void)' is a prototype, not an identifier list
_C_TYPE_WORDS = frozenset((
    "void char short int long float double signed unsigned _Bool _Complex const volatile restrict register auto static "
    "extern struct union enum typedef inline __int8 __int16 __int32 __int64 __cdecl __stdcall __fastcall __vectorcall "
    "__declspec __restrict __unaligned __ptr32 __ptr64").split())
_IDENTIFIER_LIST_RE = re.compile(r"\s*(?:[A-Za-z_]\w*\s*(?:,\s*[A-Za-z_]\w*\s*)*)?")
# the parameter declarations of an old-style (K&R) definition: declarations that end with ';' (no braces), then the body
_KR_DECLARATIONS_RE = re.compile(r"(?:[A-Za-z_][^;{}]*;\s*)+\{")


def find_symbol_uses(text: str, symbol: str) -> dict:
    """Where ``symbol`` occurs in C source text: {"definitions", "declarations", "uses", "mentions", "old_style"} as
    line lists, and "spans": (first line, last line) of every definition and declaration, from the name to the '{'
    or ';'.

    A definition is ``symbol ( ... ) {`` at file scope, or an old-style (K&R) definition ``symbol ( a, b ) double a;
    float b; {``; a declaration ends with ';' or ','; a use is anything else in code (a call, a function pointer); a
    mention is an occurrence only in a comment, a string or a dead '#if 0' branch or directive. "old_style" lists the
    definitions written without a parameter type list: an identifier list, or empty parentheses (``(void)`` is a
    prototype).
    """
    raw = _normalise_newlines(text)
    code = _without_preprocessor(strip_c_comments(raw))
    res: dict = {"definitions": [], "declarations": [], "uses": [], "mentions": [], "spans": [], "old_style": []}
    word = re.compile(r"\b" + re.escape(symbol) + r"\b")
    code_lines: set = set()
    depth, pos = 0, 0
    for m in re.finditer(r"\b" + re.escape(symbol) + r"\s*\(", code):
        seg = code[pos:m.start()]
        depth += seg.count("{") - seg.count("}")
        pos = m.start()
        line = code.count("\n", 0, m.start()) + 1
        code_lines.add(line)
        if depth > 0:
            res["uses"].append(line)
            continue
        k, par = m.end() - 1, 0
        while k < len(code):
            if code[k] == "(":
                par += 1
            elif code[k] == ")":
                par -= 1
                if par == 0:
                    break
            k += 1
        rest = code[k + 1:].lstrip()
        end_at = k + 1 + (len(code[k + 1:]) - len(rest))      # the first character after ')' that is not blank
        params = code[m.end():k]
        old = _IDENTIFIER_LIST_RE.fullmatch(params) is not None and not set(re.findall(r"\w+", params)) & _C_TYPE_WORDS
        if rest.startswith("{"):
            kind = "definitions"
        elif rest[:1] in (";", ","):
            kind, old = "declarations", False
        else:
            kr = _KR_DECLARATIONS_RE.match(rest) if old and params.strip() else None
            kind, old = ("definitions", True) if kr else ("uses", False)
            if kr:
                end_at += kr.end() - 1                          # the '{' of the body
        res[kind].append(line)
        if kind != "uses":
            end = code.count("\n", 0, min(len(code), end_at)) + 1
            res["spans"].append((line, end))
        if kind == "definitions" and old:
            res["old_style"].append(line)
    for m in word.finditer(code):
        line = code.count("\n", 0, m.start()) + 1
        if line not in code_lines:
            code_lines.add(line)
            res["uses"].append(line)
    for m in word.finditer(raw):
        line = raw.count("\n", 0, m.start()) + 1
        if line not in code_lines and line not in res["mentions"]:
            res["mentions"].append(line)
    return res


def include_guard(text: str) -> Optional[str]:
    """The include-guard macro of a header (``#ifndef X`` directly followed by ``#define X``), or None."""
    clean = strip_c_comments(text)
    m = re.search(r"#\s*ifndef\s+(\w+)\s+#\s*define\s+(\w+)\b", clean)
    if m and m.group(1) == m.group(2):
        return m.group(1)
    m = re.search(r"#\s*if\s+!\s*defined\s*\(?\s*(\w+)\s*\)?\s+#\s*define\s+(\w+)\b", clean)
    return m.group(1) if m and m.group(1) == m.group(2) else None


def _code_tokens(text: str) -> str:
    return " ".join(strip_c_comments(text, keep_literals=True).split())


def modified_interface_copies(interface_header: Path, headers: Iterable[Path]) -> list[Path]:
    """Headers that carry the include guard of the interface header but differ from it in code."""
    try:
        itext = Path(interface_header).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    guard = include_guard(itext)
    if not guard:
        return []
    itok = _code_tokens(itext)
    bad = []
    for h in dict.fromkeys(Path(x) for x in headers):
        if _same_file(h, Path(interface_header)):
            continue
        try:
            t = h.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if include_guard(t) == guard and _code_tokens(t) != itok:
            bad.append(h)
    return bad


_HOST_HINT_RE = re.compile(r"(^stm32|_hal(_\w+)?\.h$|^hal_|cmsis|^core_cm\d|^freertos\.h$|^cmsis_os|^arm_math\.h$)", re.I)


def _host_hints(text: str) -> list[tuple[int, str]]:
    hints = []
    clean = strip_c_comments(text, keep_literals=True)
    for m in re.finditer(r"^[ \t]*#[ \t]*include[ \t]*[<\"]([^>\"]+)[>\"]", clean, re.M):
        name = Path(m.group(1)).name
        if _HOST_HINT_RE.search(name):
            hints.append((clean.count("\n", 0, m.start()) + 1, m.group(1)))
    return hints


# ---------------------------------------------------------------------------------------------- PE / COFF
def pe_info(path_or_bytes: Union[str, Path, bytes]) -> tuple[int, list[str]]:
    """(machine, exported names) of a Windows DLL. Raises ValueError when the data is not a PE image."""
    data = path_or_bytes if isinstance(path_or_bytes, (bytes, bytearray)) else Path(path_or_bytes).read_bytes()
    try:
        if data[:2] != b"MZ":
            raise ValueError("no MZ header")
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            raise ValueError("no PE signature")
        machine, nsec = struct.unpack_from("<HH", data, pe + 4)
        opt_size = struct.unpack_from("<H", data, pe + 20)[0]
        opt = pe + 24
        magic = struct.unpack_from("<H", data, opt)[0]
        if magic == 0x20B:
            ndirs_off, dirs_off = opt + 108, opt + 112
        elif magic == 0x10B:
            ndirs_off, dirs_off = opt + 92, opt + 96
        else:
            raise ValueError(f"unknown optional header magic {magic:#x}")
        if struct.unpack_from("<I", data, ndirs_off)[0] < 1:
            return machine, []
        exp_rva, _exp_size = struct.unpack_from("<II", data, dirs_off)
        if exp_rva == 0:
            return machine, []
        sections = []
        for i in range(nsec):
            s = opt + opt_size + 40 * i
            vsize, va, rsize, rptr = struct.unpack_from("<IIII", data, s + 8)
            sections.append((va, max(vsize, rsize), rptr))

        def off(rva: int) -> int:
            for va, size, rptr in sections:
                if va <= rva < va + size:
                    return rptr + rva - va
            raise ValueError(f"RVA {rva:#x} outside every section")

        # IMAGE_EXPORT_DIRECTORY: NumberOfNames at +24, AddressOfNames at +32
        e = off(exp_rva)
        n_names = struct.unpack_from("<I", data, e + 24)[0]
        names_rva = struct.unpack_from("<I", data, e + 32)[0]
        names = []
        if n_names:
            base = off(names_rva)
            for i in range(n_names):
                p = off(struct.unpack_from("<I", data, base + 4 * i)[0])
                names.append(data[p:data.index(b"\0", p)].decode("ascii", errors="replace"))
        return machine, names
    except (struct.error, IndexError) as ex:
        raise ValueError(f"truncated or damaged PE image ({ex})") from ex


def coff_symbols(path: Union[str, Path]) -> Optional[tuple[set, set, set]]:
    """(externally defined names, file-scope static names, referenced but undefined external names) of a COFF
    object, or None for formats this reader does not know (/GL or /bigobj objects)."""
    try:
        data = Path(path).read_bytes()
        machine, nsec, _ts, symptr, nsyms = struct.unpack_from("<HHIII", data, 0)
        if machine == 0 and nsec == 0xFFFF:
            return None
        strtab = symptr + 18 * nsyms
        defined, static, undefined = set(), set(), set()
        i = 0
        while i < nsyms:
            o = symptr + 18 * i
            raw = data[o:o + 8]
            if raw[:4] == b"\0\0\0\0":
                so = strtab + struct.unpack_from("<I", data, o + 4)[0]
                name = data[so:data.index(b"\0", so)].decode("ascii", errors="replace")
            else:
                name = raw.rstrip(b"\0").decode("ascii", errors="replace")
            _value, secnum, _typ, sclass, naux = struct.unpack_from("<IhHBB", data, o + 8)
            if secnum > 0 and sclass == 2:
                defined.add(name)
            elif secnum > 0 and sclass == 3:
                static.add(name)
            elif secnum == 0 and sclass == 2:
                undefined.add(name)
            i += 1 + naux
        return defined, static, undefined
    except (OSError, struct.error, ValueError, IndexError):
        return None


# ---------------------------------------------------------------------------------------------- internal state
# The v2 contract hands all state to the DUT through the caller-owned arrays. Firmware that keeps state of its own
# (static or global variables) is still built and run (decision of the team lead, 2026-11-13): the builder lists
# those variables from the object files, and every result of such firmware carries a note.
_IMAGE_SCN_CNT_CODE = 0x00000020
_IMAGE_SCN_MEM_WRITE = 0x80000000
_BLOCK_STATIC_RE = re.compile(r"^\?([A-Za-z_]\w*)@\?[0-9A-Z]+\?\?([A-Za-z_]\w*)@@9@9$")     # 'static int n;' inside f()
_COMPILER_OBJECT_PREFIXES = ("$", ".", "__real@", "__xmm@", "__ymm@", "??_C@")                # literals, section names
MISRA_SCOPE_RULES = "MISRA C:2012 Rules 8.7 and 8.9 (advisory)"


def mutable_objects(path: Union[str, Path]) -> Optional[list[dict]]:
    """The variables a COFF object file keeps in writable memory: [{'name', 'scope': 'file' | 'function',
    'function', 'linkage': 'external' | 'internal', 'section'}], in symbol-table order, or None for formats this
    reader does not know (/GL or /bigobj objects). A 'const' object lies in read-only memory and is not listed; a
    block-scope 'static' variable is listed with the function that declares it. This reads what the compiler made,
    so comments, macros and conditional compilation cannot hide a variable."""
    try:
        data = Path(path).read_bytes()
        machine, nsec, _ts, symptr, nsyms, opt_size, _chars = struct.unpack_from("<HHIIIHH", data, 0)
        if machine == 0 and nsec == 0xFFFF:
            return None
        sections = []
        for k in range(nsec):
            o = 20 + opt_size + 40 * k
            sections.append((data[o:o + 8].rstrip(b"\0").decode("ascii", errors="replace"),
                             struct.unpack_from("<I", data, o + 36)[0]))
        strtab = symptr + 18 * nsyms
        out: list[dict] = []
        i = 0
        while i < nsyms:
            o = symptr + 18 * i
            raw = data[o:o + 8]
            if raw[:4] == b"\0\0\0\0":
                so = strtab + struct.unpack_from("<I", data, o + 4)[0]
                name = data[so:data.index(b"\0", so)].decode("ascii", errors="replace")
            else:
                name = raw.rstrip(b"\0").decode("ascii", errors="replace")
            value, secnum, _typ, sclass, naux = struct.unpack_from("<IhHBB", data, o + 8)
            i += 1 + naux
            if sclass not in (2, 3) or name.startswith(_COMPILER_OBJECT_PREFIXES):
                continue
            if secnum > 0:
                section, flags = sections[secnum - 1]
                if not flags & _IMAGE_SCN_MEM_WRITE or flags & _IMAGE_SCN_CNT_CODE:
                    continue
            elif secnum == 0 and sclass == 2 and value > 0:
                section = "common"                    # 'int g;' at file scope without an initialiser
            else:
                continue
            m = _BLOCK_STATIC_RE.match(name)
            out.append({"name": m.group(1) if m else name, "scope": "function" if m else "file",
                        "function": m.group(2) if m else None,
                        "linkage": "external" if sclass == 2 else "internal", "section": section})
        return out
    except (OSError, struct.error, ValueError, IndexError):
        return None


def internal_state_names(state: Optional[dict], limit: int = 6) -> str:
    """'s_tick, g_mode, calls (in helper) and 2 more' for the objects of a record's "internal_state" block."""
    objs = list((state or {}).get("objects") or [])
    names = [o["name"] + (f" (in {o['function']})" if o.get("function") else "") for o in objs[:limit]]
    more = len(objs) - len(names)
    return ", ".join(names) + (f" and {more} more" if more > 0 else "")


def internal_state_note(state: Optional[dict], *, where: str = "host") -> Optional[str]:
    """The note every result of firmware with internal state carries, or None when the build record lists no such
    variable (also for a record of an older builder, which has no "internal_state" block).

    ``where`` words the reset part: "build" for the build record, "host" for a Tier A result, "closed_loop_reset"
    for a Tier B result whose engine called the reset entry when the simulation started, "closed_loop" for a Tier B
    result without that call (:func:`closed_loop_note_where` picks between the two from a run record). The platform
    does not check MISRA C: the note only points at the two advisory rules on the scope and linkage of objects."""
    if where not in ("build", "host", "closed_loop", "closed_loop_reset"):
        raise ValueError(f"where must be 'build', 'host', 'closed_loop' or 'closed_loop_reset', got {where!r}")
    objs = list((state or {}).get("objects") or [])
    if not objs:
        return None
    n = len(objs)
    reset = (state or {}).get("reset_entry")
    if where == "closed_loop_reset" and reset:
        how = f"The closed loop called its reset entry {reset} when the simulation started."
    elif where in ("closed_loop", "closed_loop_reset"):
        how = "The closed loop called no reset entry in this run, so the start state of the firmware was left to Simulink."
    elif not reset:
        how = f"It defines no reset entry ({RESET_ENTRY}), so a result can depend on the runs before it."
    elif where == "build":
        how = f"It defines the reset entry {reset}, which the host runner calls before every scenario."
    else:
        how = f"The platform called its reset entry {reset} before the run."
    return (f"Note: this firmware keeps internal state in {n} static or global variable{'s' if n != 1 else ''} "
            f"({internal_state_names(state)}). {how} The platform does not check MISRA C; a review of these "
            f"variables against {MISRA_SCOPE_RULES} is recommended.")


def closed_loop_note_where(record: Optional[dict]) -> str:
    """The ``where`` of :func:`internal_state_note` for a Tier B run record: "closed_loop_reset" when the engine of
    that run named the reset entry it called (result.json ``dut.reset_entry``), else "closed_loop"."""
    engine = (record or {}).get("engine") if isinstance(record, dict) else None
    dut = engine.get("dut") if isinstance(engine, dict) else None
    return "closed_loop_reset" if isinstance(dut, dict) and dut.get("reset_entry") else "closed_loop"


# ---------------------------------------------------------------------------------------------- interface probe
# The warnings the probe turns into errors (/we): a definition that contradicts a declaration of the same function in
# parameter types, count, return type, linkage or storage class, and an old-style (K&R) definition (C4131).
# C2371 / C2373 / C2375 are errors already and cannot be disabled by a pragma.
PROBE_WARNINGS_AS_ERRORS = ("C4026", "C4028", "C4029", "C4030", "C4031", "C4131", "C4211", "C4273")
# C4131 ('uses old-style declarator') is a level-4 warning; the probe compiles at /W1 and raises it to level 1 (/w1)
PROBE_LEVEL1_WARNINGS = ("C4131",)
_PRAGMA_WARNING_LINE_RE = re.compile(r"^[ \t]*#[ \t]*pragma[ \t]+warning\b.*$", re.M)
_LINE_MARK_RE = re.compile(r'^[ \t]*#[ \t]*(?:line[ \t]+)?(\d+)(?:[ \t]+"((?:[^"\\]|\\.)*)")?[ \t]*$')
_PRAGMA_OPERATOR_RE = re.compile(r"(?<![A-Za-z0-9_])(__pragma|_Pragma)\s*\(")


def strip_warning_pragmas(text: str) -> tuple[str, int]:
    """``text`` with every warning pragma blanked (newlines kept, so line numbers stay): ``#pragma warning(...)`` lines
    and the operators ``__pragma(warning(...))`` / ``_Pragma("warning(...)")``. Other pragmas stay. Returns (text,
    number of pragmas removed)."""
    count = len(_PRAGMA_WARNING_LINE_RE.findall(text))
    text = _PRAGMA_WARNING_LINE_RE.sub("", text)
    out, i, n = [], 0, len(text)
    while True:
        m = _PRAGMA_OPERATOR_RE.search(text, i)
        if not m:
            out.append(text[i:])
            break
        out.append(text[i:m.start()])
        j, depth = m.end(), 1
        while j < n and depth:
            c = text[j]
            if c in "\"'":                       # a literal may hold parentheses
                k = j + 1
                while k < n and text[k] != c and text[k] != "\n":
                    k += 2 if text[k] == "\\" else 1
                j = k
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            j += 1
        inner = text[m.end():j - 1].strip()
        if m.group(1) == "_Pragma":
            inner = inner.strip().strip('"').replace('\\"', '"').replace("\\\\", "\\")
        if re.match(r"\s*warning\b", inner):
            out.append(_blank(text[m.start():j]))
            count += 1
        else:
            out.append(text[m.start():j])
        i = j
    return "".join(out), count


def preprocessed_line_map(text: str) -> tuple[str, list]:
    """(text with every ``#line`` marker blanked, origin) for the output of ``cl /P`` (or /E): origin[k] is the
    (file, line) the k-th line (0-based) came from, or (None, None) for a marker line. Blanking the markers keeps the
    line count, so a diagnostic of the compiled text on line L maps back to origin[L - 1]."""
    lines = text.split("\n")
    origin: list = []
    cur_file, cur_line = None, None
    for k, ln in enumerate(lines):
        m = _LINE_MARK_RE.match(ln) if ln.lstrip().startswith("#") else None
        if m:
            cur_line = int(m.group(1))
            if m.group(2) is not None:
                cur_file = m.group(2).replace("\\\\", "\\")
            lines[k] = ""
            origin.append((None, None))
            continue
        origin.append((cur_file, cur_line))
        if cur_line is not None:
            cur_line += 1
    return "\n".join(lines), origin


def _where(file: Optional[str], line: Optional[int]) -> str:
    """'name(line)' as diagnostics show a location."""
    return (Path(file).name if file else "?") + (f"({line})" if line else "")


def _origin_where(origin: list, line: Optional[int], fallback: str) -> str:
    """'name(line)' in the original file of line ``line`` of a preprocessed text (origin of preprocessed_line_map)."""
    ofile, oline = origin[line - 1] if line and 0 < line <= len(origin) else (None, None)
    return _where(ofile or fallback, oline)


# ---------------------------------------------------------------------------------------------- build
def _check_name(name: str) -> str:
    stem = name[:-4] if name.lower().endswith(".dll") else name
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.\-]*", stem or ""):
        raise ValueError(f"DLL name must be a plain file name without folders, got {name!r}")
    return stem


def _opt_flags(flags: Union[str, Sequence[str], None]) -> list[str]:
    if flags is None:
        return list(DEFAULT_OPT_FLAGS)
    items = flags.split() if isinstance(flags, str) else [str(f) for f in flags]
    for f in items:
        if f in _FORBIDDEN_FLAGS or any(f.startswith(p) for p in _FORBIDDEN_FLAG_PREFIXES):
            raise ValueError(f"compiler flag {f!r} is set by the platform build rules and cannot be passed")
    return items


@contextlib.contextmanager
def _out_dir_lock(out_dir: Path, wait_s: float = 600.0, stale_s: float = 900.0):
    """One build at a time per output folder; a lock older than stale_s, or waited on for wait_s, is broken."""
    lock = out_dir / ".dut_build.lock"
    t0 = time.monotonic()
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {time.time():.0f}".encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                age = time.time() - lock.stat().st_mtime
            except OSError:
                continue
            if age > stale_s or time.monotonic() - t0 > wait_s:
                _try_unlink(lock)
                continue
            time.sleep(0.2)
    try:
        yield
    finally:
        _try_unlink(lock)


class _Builder:
    read_first_codes = WARNINGS_TO_READ_FIRST

    def __init__(self, sources, include_dirs, out_dir, name, entry, interface_header, def_file, flags, warn_only=None):
        self.out_dir = out_dir
        self.name = name
        self.entry = entry
        self.sources = list(dict.fromkeys(Path(os.path.abspath(s)) for s in sources))
        self.user_includes = list(dict.fromkeys(Path(os.path.abspath(d)) for d in include_dirs))
        self.ih = Path(os.path.abspath(interface_header)) if interface_header else None
        self.df = Path(os.path.abspath(def_file)) if def_file else None
        self.opt = flags
        self.includes = list(self.user_includes)
        if self.ih is not None and not any(_same_file(self.ih.parent, d) for d in self.includes):
            self.includes.append(self.ih.parent)     # '#include "bms_dut_v2.h"' works without a team copy
        self.record_path = out_dir / RECORD_NAME
        self.dll_path = out_dir / f"{name}.dll"
        self.tc: Optional[Toolchain] = None
        self.tmp: Optional[Path] = None
        self.log: list[str] = []
        self.tool_output: list[str] = []
        self.notes: list[str] = []
        self.included: dict = {}
        self.headers: list[Path] = []
        self.exports: list[str] = []
        self.machine = 0
        self.symbols: Optional[tuple] = None
        self.optional: list[str] = []                # keys of OPTIONAL_ENTRIES the sources define
        self.fault_entries: list[str] = []           # keys of FAULT_ENTRIES the sources define
        descriptor = {"name": name, "entry": entry, "sources": [_posix(s) for s in self.sources],
                      "include_dirs": [_posix(d) for d in self.user_includes]}
        self.compile_flags = ["/nologo", *PLATFORM_FLAGS, *self.opt] + ([f"/FI{self.ih}"] if self.ih else [])
        self.link_flags = ["/LD", "/link"] + ([f"/DEF:{self.df}"] if self.df else []) + ["/Brepro"]
        # the build of firmware with a drafted adapter: the folder of the firmware's own files (module docstring)
        self.warn_only_dir = Path(os.path.abspath(warn_only)) if warn_only is not None else None
        self.warn_only = [s for s in self.sources if self._own(s)]
        self.own_warnings: list = []    # (compiled source, file of the warning, Diagnostic), compile with the interface header
        self.rec: dict = {
            "schema": RECORD_SCHEMA, "status": None, "created_utc": datetime.now(timezone.utc).isoformat(),
            "name": name, "entry": entry,
            "interface": {"header": _posix(self.ih), "sha256": None, "include_guard": None},
            "sources": [], "headers": [], "included_headers": [],
            "include_dirs": [_posix(d) for d in self.includes],
            "compiler": None,
            "flags": " ".join(self.compile_flags[1:] + ["/LD"]),
            "link_flags": " ".join(self.link_flags),
            "def_file": {"path": _posix(self.df), "sha256": None} if self.df else None,
            "dll": None, "log": LOG_NAME, "log_tail": "", "reason": "", "reason_code": None,
            "internal_state": None, "command": None, "telemetry": None, "report": None,
            "descriptor": descriptor, "descriptor_sha256": descriptor_sha256(descriptor), "inputs_sha256": None,
            "notes": [], "builder": {"module": "bms_core.dut_build", "version": BUILDER_VERSION},
        }
        if self.warn_only_dir is not None:          # no other build has this block
            self.rec["warn_only"] = {"folder": _posix(self.warn_only_dir), "sources": [_posix(s) for s in self.warn_only],
                                     "flags": " ".join(self.own_flags(self.compile_flags)[1:] + ["/LD"]),
                                     "warnings": 0, "by_code": {}, "by_file": [], "read_first": {}}

    # -- the firmware's own files of an adapter build -----------------------------------------------------
    def _own(self, path) -> bool:
        """Whether ``path`` lies under the folder of the firmware's own files (``warn_only``)."""
        if self.warn_only_dir is None or not path:
            return False
        base = os.path.normcase(str(self.warn_only_dir)).rstrip("\\/") + os.sep
        return os.path.normcase(os.path.abspath(str(path))).startswith(base)

    def own_flags(self, flags: list) -> list:
        """The compile flags of a firmware source of an adapter build: the same without /WX."""
        return [f for f in flags if f != "/WX"]

    def _count_own(self, src: Path, found: list, record: bool) -> tuple:
        """The diagnostics of one firmware source of an adapter build as (those that still stop the build, whether one
        of its warnings does). A warning is counted (``record``: in the compile with the interface header) and taken
        out of the list. A warning in a file outside the folder of the firmware (a drafted header, a file of a platform
        part) stays and stops the build, as it does in every other source."""
        keep, stop = [], False
        for d in found:
            if d.severity != "warning":
                keep.append(d)
                continue
            path = os.path.abspath(d.file) if d.file and os.path.isabs(d.file) else ""
            if path and os.path.isfile(path) and not self._own(path):
                keep.append(d)
                stop = True
            elif record:
                self.own_warnings.append((src, Path(path) if path and self._own(path) else src, d))
        return keep, stop

    def note_own_warnings(self) -> None:
        """Fill the block ``warn_only`` of the record: the warnings of the firmware's own files in all, per code and
        per file. A line of a header that several sources include is counted once."""
        if self.warn_only_dir is None:
            return
        first_seen, by_file, by_code = {}, {}, {}
        for src, path, d in self.own_warnings:
            key = (os.path.normcase(str(path)), d.line, d.code, d.message)
            if first_seen.setdefault(key, src) != src:
                continue                    # the same line of a header, reported again in the compile of another source
            by_file.setdefault(_posix(path), {})
            by_file[_posix(path)][d.code] = by_file[_posix(path)].get(d.code, 0) + 1
            by_code[d.code] = by_code.get(d.code, 0) + 1
        self.rec["warn_only"].update(
            warnings=sum(by_code.values()), by_code=dict(sorted(by_code.items())),
            by_file=[{"path": p, "warnings": sum(c.values()), "by_code": dict(sorted(c.items()))}
                     for p, c in sorted(by_file.items())],
            read_first={c: n for c, n in sorted(by_code.items()) if c in self.read_first_codes})

    def own_entry_problem(self) -> Optional[tuple]:
        """interface_failed when a warning of a firmware source of an adapter build says that the entry is defined in
        the old style or contradicts the interface header. Without /WX such a warning does not stop the compile, and
        the signature check must not depend on which file defines the entry."""
        if self.ih is None or not self.own_warnings:
            return None
        diags = [d for _src, _path, d in self.own_warnings]
        spans = self._entry_spans()
        old = self._entry_diagnostics(diags, _OLD_STYLE_CODES, spans)
        if old:
            return self.old_style_failure(_where(old[0].file, old[0].line))
        conflicts = self._entry_conflicts(diags, spans)
        if conflicts:
            return (STATUS_INTERFACE_FAILED,
                    f"interface check failed: the definition of {self.entry} does not match its declaration in the "
                    f"platform interface header {self.ih.name}: {english_diagnostic(conflicts[0])}", DUT_INTERFACE)
        return None

    # -- steps -----------------------------------------------------------------------------------------
    def previous_record_dll_stems(self) -> list[str]:
        """DLL base names (other than this build's) that the previous record of the output folder names: the DLL of
        an earlier build with another name, which must not outlive the record that vouched for it."""
        try:
            prev = json.loads(self.record_path.read_text(encoding="utf-8-sig")) if self.record_path.is_file() else None
        except (OSError, ValueError):
            return []
        if not isinstance(prev, dict):
            return []
        names = []
        d = prev.get("dll")
        if isinstance(d, dict) and d.get("path"):
            names.append(Path(str(d["path"])).name)
        if prev.get("name"):
            names.append(f"{prev['name']}.dll")
        names += [Path(str(a.get("path", ""))).name for a in prev.get("artifacts") or [] if isinstance(a, dict)]
        stems = []
        for nm in names:
            if nm.lower().endswith(".dll") and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.\-]*", nm[:-4]) \
                    and nm[:-4].lower() != self.name.lower() and nm[:-4] not in stems:
                stems.append(nm[:-4])
        return stems

    def clean_previous(self) -> Optional[str]:
        """Delete the record first (a later failure must never leave an 'ok' record), then the old outputs: this
        build's DLL and the DLL of the previous record when it has another name."""
        others = self.previous_record_dll_stems()
        for p in (self.record_path, self.out_dir / LOG_NAME):
            if not _try_unlink(p):
                return f"could not delete the previous {p.name} in {self.out_dir}"
        for p in self.out_dir.glob(".dut_build_tmp_*"):
            shutil.rmtree(p, ignore_errors=True)
        for stem in [self.name, *others]:
            for p in self.out_dir.glob(f"{stem}.dll.stale-*"):
                _try_unlink(p)
            for ext in (".dll", ".lib", ".exp", ".def"):       # .def: the export file a build with an optional entry wrote
                p = self.out_dir / f"{stem}{ext}"
                if not (p.exists() or p.is_symlink()):
                    continue
                if _try_unlink(p):
                    if stem != self.name and ext == ".dll":
                        self.notes.append(f"the previous build of this folder made {p.name}; it was deleted")
                    continue
                aside = p.with_name(f"{p.name}.stale-{int(time.time() * 1000)}")
                try:
                    p.rename(aside)
                    self.notes.append(f"the previous {p.name} was in use by another program and was moved to {aside.name}")
                except OSError as e:
                    if ext == ".dll" and stem == self.name:
                        return (f"the previous {p.name} in {self.out_dir} could not be deleted or moved aside "
                                f"({e.strerror or e}); close the program that loaded it and build again")
                    if ext == ".dll":
                        self.notes.append(f"the previous {p.name} could not be deleted ({e.strerror or e}); the build "
                                          f"record of this folder no longer vouches for it, so it is refused when loaded")
        return None

    def check_inputs(self) -> Optional[tuple]:
        self.rec["sources"] = [{"path": _posix(s), "sha256": _sha256_file(s) if s.is_file() else None}
                               for s in self.sources]
        if self.ih is not None:
            self.rec["interface"]["sha256"] = _sha256_file(self.ih) if self.ih.is_file() else None
            if self.ih.is_file():
                self.rec["interface"]["include_guard"] = include_guard(self.ih.read_text(encoding="utf-8", errors="replace"))
        if self.df is not None:
            self.rec["def_file"]["sha256"] = _sha256_file(self.df) if self.df.is_file() else None
        headers: list[Path] = []
        for d in self.includes:
            if d.is_dir():
                headers += sorted(p for p in d.rglob("*") if p.suffix.lower() == ".h" and p.is_file())[:5000]
        for s in self.sources:
            if s.parent.is_dir():
                headers += sorted(p for p in s.parent.glob("*") if p.suffix.lower() == ".h" and p.is_file())
        self.headers = list(dict.fromkeys(headers))
        self.rec["headers"] = [{"path": _posix(h), "sha256": _sha256_file(h)} for h in self.headers]
        if not self.sources:
            return STATUS_BUILD_FAILED, "build failed: no source files were given", DUT_MISSING_SOURCE
        missing = [s for s in self.sources if not s.is_file()] + [d for d in self.user_includes if not d.is_dir()]
        if missing:
            what = ", ".join(_posix(m) for m in missing[:5]) + (" ..." if len(missing) > 5 else "")
            return (STATUS_BUILD_FAILED, f"build failed: {len(missing)} source file(s) or include folder(s) "
                    f"missing on disk: {what}", DUT_MISSING_SOURCE)
        if self.ih is not None and not self.ih.is_file():
            return STATUS_BUILD_FAILED, f"build failed: the interface header {_posix(self.ih)} does not exist", DUT_BUILD_FAILED
        if self.df is not None and not self.df.is_file():
            return STATUS_BUILD_FAILED, f"build failed: the export file {_posix(self.df)} does not exist", DUT_BUILD_FAILED
        return None

    def run_tool(self, args: list, cwd: Path, title: str) -> tuple[int, str]:
        rc, out = _run(args, cwd, self.tc.env)
        shown, includes = [], []
        for ln in out.splitlines():
            m = _INCLUDE_NOTE_RE.match(ln.rstrip())
            if m and "/showIncludes" in args and not _DIAG_RE.search(ln):
                includes.append(m.group("path").strip())
            else:
                shown.append(ln)
        sysdirs = self.tc.system_include_dirs()
        for inc in includes:
            norm = os.path.normcase(os.path.normpath(inc))
            if not any(norm.startswith(s.rstrip("\\") + "\\") for s in sysdirs):
                self.included.setdefault(norm, inc)
        self.log.append(f"$ {subprocess.list2cmdline([str(a) for a in args])}\n" + "\n".join(shown) + f"\n[{title}: exit {rc}]")
        self.tool_output += [ln for ln in shown if ln.strip()]
        return rc, "\n".join(shown)

    def compile_all(self, force_include: bool, objdir: Path) -> tuple[bool, list[Diagnostic], list[Path]]:
        objdir.mkdir(parents=True, exist_ok=True)
        flags = self.compile_flags if force_include else [f for f in self.compile_flags if not f.startswith("/FI")]
        incs = [a for d in self.includes for a in ("/I", str(d))]
        ok, diags, objs = True, [], []
        for i, src in enumerate(self.sources):
            obj = objdir / f"{i:02d}_{src.stem}.obj"
            own = src in self.warn_only            # a firmware source of an adapter build: warnings counted, no /WX
            args = [self.tc.cl, *(self.own_flags(flags) if own else flags), "/showIncludes", *incs, "/LD", "/c", str(src),
                    f"/Fo{obj}"]
            rc, out = self.run_tool(args, objdir, f"compile {src.name}" + ("" if force_include else " without /FI"))
            found, stop = parse_diagnostics(out), False
            if own:
                found, stop = self._count_own(src, found, force_include)
            diags += found
            if rc != 0 or not obj.is_file() or stop:
                ok = False
            objs.append(obj)
        return ok, diags, objs

    def _entry_spans(self) -> dict:
        """{normalised source path: [(first line, last line), ...]}: the entry's definitions and declarations in the
        sources as written (find_symbol_uses)."""
        spans: dict = {}
        for src in self.sources:
            try:
                uses = find_symbol_uses(src.read_text(encoding="utf-8", errors="replace"), self.entry)
                spans[os.path.normcase(str(src))] = uses["spans"]
            except OSError:
                pass
        return spans

    def _on_entry(self, d: Diagnostic, spans: list) -> bool:
        """The diagnostic names the entry, or lies on a line of its definition or declarations (``spans`` of the
        diagnostic's file)."""
        q = re.search(r"'([^']+)'", d.message)
        return bool(q and q.group(1) == self.entry) or (d.line is not None and any(a <= d.line <= b for a, b in spans))

    def _entry_diagnostics(self, diags: list[Diagnostic], codes: set, spans: dict) -> list[Diagnostic]:
        return [d for d in diags
                if d.code in codes and self._on_entry(d, spans.get(os.path.normcase(os.path.abspath(d.file)), []))]

    def _entry_conflicts(self, diags: list[Diagnostic], spans: Optional[dict] = None) -> list[Diagnostic]:
        """Diagnostics that say the entry's definition contradicts a declaration of it (parameter or return types,
        linkage, calling convention): on a line of the entry's definition or naming the entry."""
        return self._entry_diagnostics(diags, _ENTRY_CONFLICT_CODES, self._entry_spans() if spans is None else spans)

    def old_style_failure(self, where: str) -> tuple:
        """interface_failed for an old-style (K&R) definition of the entry at ``where`` ('file(line)')."""
        return (STATUS_INTERFACE_FAILED,
                f"interface check failed: {where}: {self.entry} is defined in the old (K&R) style, without a parameter "
                f"type list; the entry must be defined in prototype form; an old-style (K&R) definition is not checked "
                f"against {self.ih.name}", DUT_INTERFACE)

    def preprocess(self, i: int, src: Path, pdir: Path, title: str) -> tuple:
        """``cl /P`` of one source with the compile flags (the interface header force-included) into ``pdir``:
        (unit, origin, warning pragmas removed, tool output). ``unit`` is the preprocessed text with its line markers
        and warning pragmas blanked (preprocessed_line_map, strip_warning_pragmas), None when the source cannot be
        preprocessed; ``origin[k]`` is the (file, line) its line k + 1 came from."""
        pdir.mkdir(parents=True, exist_ok=True)
        pre = pdir / f"{i:02d}_{src.stem}.i"
        incs = [a for d in self.includes for a in ("/I", str(d))]
        rc, out = self.run_tool([self.tc.cl, *self.compile_flags, *incs, "/LD", "/P", f"/Fi{pre}", str(src)], pdir,
                                f"{title}: preprocess {src.name}")
        if rc != 0 or not pre.is_file():
            return None, [], 0, out
        unit, origin = preprocessed_line_map(pre.read_bytes().decode("latin-1").replace("\r\n", "\n"))
        unit, removed = strip_warning_pragmas(unit)
        return unit, origin, removed, out

    def old_style_in_sources(self) -> Optional[str]:
        """'file(line)' of an old-style (K&R) definition of the entry in the preprocessed sources, or None (also when
        no source can be preprocessed). Pragmas do not matter: the text itself is read."""
        for i, src in enumerate(self.sources):
            unit, origin, _n, _out = self.preprocess(i, src, self.tmp / "old_style", "old-style check")
            if unit is not None:
                lines = find_symbol_uses(unit, self.entry)["old_style"]
                if lines:
                    return _origin_where(origin, lines[0], src.name)
        return None

    def classify_compile_failure(self, diags_fi: list[Diagnostic]) -> tuple:
        if self.ih is not None:
            spans = self._entry_spans()
            # the counted warnings of the firmware's own files of an adapter build are read for the entry too
            about_entry = diags_fi + [d for _src, _path, d in self.own_warnings]
            old = self._entry_diagnostics(about_entry, _OLD_STYLE_CODES, spans)
            if old:
                return self.old_style_failure(_where(old[0].file, old[0].line))
            # a pragma can hide C4131, and an old-style entry can fail for another reason (C4026 for '()', C4244 in the
            # body of a K&R entry with float parameters, which are promoted to double): read the preprocessed text
            where = self.old_style_in_sources()
            if where:
                return self.old_style_failure(where)
            conflicts = self._entry_conflicts(about_entry, spans)
            if conflicts:
                return (STATUS_INTERFACE_FAILED,
                        f"interface check failed: the definition of {self.entry} does not match its declaration in the "
                        f"platform interface header {self.ih.name}: {english_diagnostic(conflicts[0])}", DUT_INTERFACE)
            plain_ok, diags_plain, _ = self.compile_all(False, self.tmp / "plain")
            if plain_ok:
                seen = {(d.code, os.path.normcase(d.file), d.line) for d in diags_plain}
                new = [d for d in diags_fi if (d.code, os.path.normcase(d.file), d.line) not in seen] or diags_fi
                d = _first_problem(new)
                return (STATUS_INTERFACE_FAILED,
                        f"interface check failed: the sources compile on their own but not against the platform "
                        f"interface header {self.ih.name} (force-included): "
                        + (english_diagnostic(d) if d else "see build.log"), DUT_INTERFACE)
        d = _first_problem(diags_fi)
        return STATUS_BUILD_FAILED, "build failed: " + (english_diagnostic(d) if d else "see build.log"), DUT_BUILD_FAILED

    def check_entry_defined(self, objs: list[Path]) -> Optional[tuple]:
        defined, static, undefined = set(), set(), set()
        for o in objs:
            r = coff_symbols(o)
            if r is None:
                self.symbols = None
                return None                 # unknown object format: the link and export checks decide
            defined |= r[0]
            static |= r[1]
            undefined |= r[2]
        self.symbols = (defined, static, undefined)
        if self.entry in defined:
            return None
        if self.entry in static:
            why = f"{self.entry} is defined static (file scope only), so the DLL cannot export it"
        else:
            why = (f"no source file defines {self.entry} (a declaration, a mention in a comment or a function with "
                   f"another name is not a definition of the entry)")
        return STATUS_INTERFACE_FAILED, f"interface check failed: {why}", DUT_INTERFACE

    def find_internal_state(self, objs: list[Path]) -> dict:
        """The record block "internal_state": the variables that keep state between calls, per source, and the reset
        entry when the sources define one."""
        objects, analysed = [], True
        for src, obj in zip(self.sources, objs):
            found = mutable_objects(obj)
            if found is None:
                analysed = False
                continue
            objects += [{**o, "source": src.name} for o in found]
        reset = self.symbols is not None and RESET_ENTRY in self.symbols[0]
        return {"analysed": analysed, "objects": objects, "reset_entry": RESET_ENTRY if reset else None}

    def check_optional_entries(self) -> Optional[tuple]:
        """The optional entries the sources define (OPTIONAL_ENTRIES): each must have external linkage and the form of
        its header. Sets self.optional and the record blocks "command", "telemetry" and "report" (the reset entry is
        named in "internal_state"). The fault entries of a simulation part (FAULT_ENTRIES) are checked the same way
        and set self.fault_entries; their definition may be in a .c file that a source includes by name."""
        self.optional = []
        self.fault_entries = []
        if self.symbols is None:
            return None
        defined, static, _ = self.symbols
        texts = None
        for key, entry in OPTIONAL_ENTRIES.items():
            symbol = entry["symbol"]
            if symbol in static and symbol not in defined:
                return (STATUS_INTERFACE_FAILED, f"interface check failed: {symbol} is defined static (file scope "
                        f"only), so the platform cannot call it", DUT_INTERFACE)
            if symbol not in defined:
                continue
            if texts is None:
                texts = [strip_c_comments(s.read_text(encoding="utf-8", errors="replace")) for s in self.sources]
            form = re.compile(r"(?<![A-Za-z0-9_])" + entry["pattern"] % symbol)
            if not any(form.search(text) for text in texts):
                return (STATUS_INTERFACE_FAILED, f"interface check failed: the {key} entry must be defined as "
                        f"'{entry['form']}' ({entry['header'].name})", DUT_INTERFACE)
            self.optional.append(key)
            if entry["values"] is not None:
                self.rec[key] = {"entry": symbol, "values": list(entry["values"])}
        with_included = None
        for key, entry in FAULT_ENTRIES.items():
            symbol = entry["symbol"]
            if symbol in static and symbol not in defined:
                return (STATUS_INTERFACE_FAILED, f"interface check failed: {symbol} is defined static (file scope "
                        f"only), so the platform cannot call it", DUT_INTERFACE)
            if symbol not in defined:
                continue
            if with_included is None:
                with_included = _texts_with_included_sources(self.sources, self.includes)
            form = re.compile(r"(?<![A-Za-z0-9_])" + entry["pattern"] % symbol)
            if not any(form.search(text) for text in with_included):
                return (STATUS_INTERFACE_FAILED, f"interface check failed: the {key} fault entry must be defined as "
                        f"'{entry['form']}' ({entry['header'].name})", DUT_INTERFACE)
            self.fault_entries.append(key)
        return None

    def record_fault_entries(self) -> None:
        """After the link: the record names every fault entry the DLL exports, in the block of its key. A caller's own
        export file may leave one out; the platform then does not offer that fault for this DLL, and the record has
        no such block."""
        for key in self.fault_entries:
            symbol = FAULT_ENTRIES[key]["symbol"]
            if symbol in self.exports:
                self.rec[key] = {"entry": symbol}

    def write_export_file(self) -> Optional[tuple]:
        """A DUT with an optional entry or a fault entry is linked with an export file written for this build: the
        step entry, the optional entries and the fault entries the sources define. Only when the build uses the
        platform's own export file."""
        if not (self.optional or self.fault_entries) or self.df is None or not _same_file(self.df, DEFAULT_DEF_FILE):
            return None
        path = self.out_dir / f"{self.name}.def"
        lines = ["; Export list written by bms_core/dut_build.py for this build: the step entry of the v2 interface",
                 "; and the optional entries the sources define (dut/interface/bms_dut_v2_*.h).",
                 f"LIBRARY {self.name}", "EXPORTS", f"    {self.entry}",
                 *[f"    {OPTIONAL_ENTRIES[key]['symbol']}" for key in self.optional],
                 *[f"    {FAULT_ENTRIES[key]['symbol']}" for key in self.fault_entries]]
        try:
            path.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
        except OSError as e:
            return (STATUS_BUILD_FAILED, f"build failed: the export file {_posix(path)} could not be written "
                    f"({e.strerror or e})", DUT_BUILD_FAILED)
        self.df = path
        self.link_flags = ["/LD", "/link", f"/DEF:{self.df}", "/Brepro"]
        self.rec["link_flags"] = " ".join(self.link_flags)
        self.rec["def_file"] = {"path": _posix(self.df), "sha256": _sha256_file(self.df), "generated": True}
        return None

    def interface_probe(self) -> Optional[tuple]:
        """Signature check that a warning pragma cannot switch off (module docstring): every source is preprocessed
        with the interface header force-included and its warning pragmas removed. An old-style (K&R) definition of the
        entry in that text is interface_failed. The text is then compiled with the declaration-conflict and old-style
        warnings as errors (C4131 raised to level 1); such a diagnostic on the entry is interface_failed too."""
        pdir = self.tmp / "probe"
        we = [f"/w1{c[1:]}" for c in PROBE_LEVEL1_WARNINGS] + [f"/we{c[1:]}" for c in PROBE_WARNINGS_AS_ERRORS]
        codes = _ENTRY_CONFLICT_CODES | _OLD_STYLE_CODES
        removed, hidden_other = 0, []
        for i, src in enumerate(self.sources):
            unit, origin, n_removed, out = self.preprocess(i, src, pdir, "interface probe")
            if unit is None:
                d = _first_problem(parse_diagnostics(out))
                return (STATUS_INTERFACE_FAILED, f"interface check failed: {src.name} could not be preprocessed for the "
                        f"signature check: " + (english_diagnostic(d) if d else "see build.log"), DUT_INTERFACE)
            removed += n_removed
            uses = find_symbol_uses(unit, self.entry)
            if uses["old_style"]:                   # read from the text: no pragma or warning level changes this
                return self.old_style_failure(_origin_where(origin, uses["old_style"][0], src.name))
            unit_path = pdir / f"{i:02d}_probe.c"
            unit_path.write_bytes(unit.encode("latin-1"))
            rc, out = self.run_tool([self.tc.cl, "/nologo", "/c", "/TC", "/W1", *we, *self.opt, "/LD", unit_path.name,
                                     f"/Fo{pdir / (unit_path.stem + '.obj')}"], pdir, f"interface probe: compile {src.name}")
            diags = parse_diagnostics(out)
            for d in (x for x in diags if x.code in codes):
                ofile, oline = origin[d.line - 1] if d.line and 0 < d.line <= len(origin) else (None, None)
                shown = Diagnostic(file=ofile or src.name, line=oline, severity="warning" if d.code.startswith("C4") else d.severity,
                                   code=d.code, message=d.message, raw=d.raw)
                if self._on_entry(d, uses["spans"]):
                    if d.code in _OLD_STYLE_CODES:
                        return self.old_style_failure(_where(shown.file, shown.line))
                    return (STATUS_INTERFACE_FAILED,
                            f"interface check failed: the definition of {self.entry} does not match its declaration in the "
                            f"platform interface header {self.ih.name}: {english_diagnostic(shown)}; the sources hide this "
                            f"diagnostic with a warning pragma ('#pragma warning', __pragma or _Pragma), which the signature "
                            f"check does not accept", DUT_INTERFACE)
                hidden_other.append(english_diagnostic(shown, warnings_are_errors=False))
            others = [d for d in diags if d.severity in ("error", "fatal error") and d.code not in codes]
            if rc != 0 and (others or not any(d.code in codes for d in diags)):
                d = _first_problem(others or diags)
                return (STATUS_INTERFACE_FAILED, f"interface check failed: the signature check could not compile {src.name} "
                        f"after preprocessing: " + (english_diagnostic(d) if d else "see build.log"), DUT_INTERFACE)
        self.rec["interface_probe"] = {"sources": len(self.sources), "warning_pragmas_ignored": removed,
                                       "warnings_as_errors": list(PROBE_WARNINGS_AS_ERRORS),
                                       "hidden_conflicts_elsewhere": hidden_other}
        for h in hidden_other:
            self.notes.append(f"a warning pragma hides a declaration conflict or an old-style definition outside the entry: {h}")
        return None

    def classify_link_failure(self, out: str, objs: list[Path]) -> tuple:
        diags = parse_diagnostics(out)
        for d in diags:
            if d.code == "LNK2001" and d.file.lower().endswith(".def"):
                if re.search(r"\b" + re.escape(self.entry) + r"\b", d.message):
                    return (STATUS_INTERFACE_FAILED, f"interface check failed: the export file lists {self.entry}, but no "
                            f"source defines it ({english_diagnostic(d)})", DUT_INTERFACE)
                return (STATUS_INTERFACE_FAILED, f"interface check failed: the export file {Path(d.file).name} lists a "
                        f"symbol that no source defines ({english_diagnostic(d)}); the DLL must define and export "
                        f"{self.entry}", DUT_INTERFACE)
        d = _first_problem(diags)
        if d is None:
            return STATUS_BUILD_FAILED, "link failed: see build.log", DUT_BUILD_FAILED
        names = None
        if d.code in ("LNK2001", "LNK2019") and self.symbols is not None:
            # names the objects reference but do not define, in the order the message gives them
            missing = self.symbols[2] - self.symbols[0]
            names = sorted((s for s in missing if s in d.message), key=d.message.find) or None
        src_of_obj = {o.name.lower(): s.name.replace(s.suffix, ".obj") for o, s in zip(objs, self.sources)}
        where = src_of_obj.get(Path(d.file).name.lower()) if d.file else None
        return (STATUS_BUILD_FAILED, "link failed: " + english_diagnostic(d, names=names, where=where), DUT_BUILD_FAILED)

    def check_dll(self, dll: Path) -> Optional[tuple]:
        try:
            machine, exports = pe_info(dll)
        except (OSError, ValueError) as e:
            return STATUS_BUILD_FAILED, f"build failed: the linker output is not a valid DLL ({e})", DUT_BUILD_FAILED
        self.exports, self.machine = exports, machine
        if machine != PE_MACHINE_X64:
            return (STATUS_BUILD_FAILED, f"build failed: the DLL is built for {PE_MACHINES.get(machine, hex(machine))}; "
                    f"the Tier A harness (64-bit Python) needs x64", DUT_BUILD_FAILED)
        if self.entry not in exports:
            hint = f"; list it in the export file {self.df.name}" if self.df else ""
            return (STATUS_INTERFACE_FAILED, f"interface check failed: the DLL does not export {self.entry} "
                    f"(exports: {', '.join(exports) or 'none'}){hint}", DUT_INTERFACE)
        return None

    # -- record ------------------------------------------------------------------------------------------
    def finish(self, status: str, reason: str, reason_code: Optional[str], dll: Optional[Path] = None) -> BuildResult:
        self.rec["included_headers"] = [{"path": _posix(p), "sha256": _sha256_file(Path(p))}
                                        for p in sorted(self.included.values(), key=lambda s: s.lower())]
        if self.tc is not None:
            inputs = {k: self.rec[k] for k in ("name", "entry", "interface", "sources", "headers", "included_headers",
                                               "flags", "link_flags", "def_file")}
            if (inputs["def_file"] or {}).get("generated"):
                # an export file written for this build lies in the output folder: its content counts, not its place
                inputs["def_file"] = {"sha256": inputs["def_file"]["sha256"], "generated": True}
                inputs["link_flags"] = inputs["link_flags"].replace(str(self.df), self.df.name)
            if self.warn_only_dir is not None:      # which sources were compiled without /WX is an input of the build
                inputs["warn_only"] = list(self.rec["warn_only"]["sources"])
            self.rec["inputs_sha256"] = _sha256_bytes(_canonical(inputs | {"compiler": self.tc.version}))
        tail = self.tool_output[-40:]
        self.rec.update(status=status, reason=_one_line(reason), reason_code=reason_code,
                        log_tail="\n".join(tail)[-4000:], notes=list(self.notes))
        header = (f"DUT build {self.rec['created_utc']}  name={self.name}  entry={self.entry}\n"
                  f"compiler: {(self.rec.get('compiler') or {}).get('path')} {(self.rec.get('compiler') or {}).get('version', '')}\n")
        try:
            (self.out_dir / LOG_NAME).write_text(header + "\n\n".join(self.log) + f"\n\nstatus: {status}\nreason: {self.rec['reason']}\n",
                                                 encoding="utf-8")
        except OSError:
            pass
        _write_json_atomic(self.record_path, self.rec)
        return BuildResult(status=status, dll=dll, record_path=self.record_path, record=self.rec,
                           log_tail=self.rec["log_tail"], reason=self.rec["reason"])

    def run(self) -> BuildResult:
        try:
            problem = self.clean_previous()
            if problem:
                return self.finish(STATUS_BUILD_FAILED, f"build failed: {problem}", DUT_BUILD_FAILED)
            problem = self.check_inputs()
            if problem:
                return self.finish(*problem)
            try:
                self.tc = get_toolchain()
            except ToolchainMissing as e:
                return self.finish(STATUS_TOOLCHAIN_MISSING,
                                   f"MSVC x64 C compiler not found: {e}. Install Visual Studio 2022 Build Tools with "
                                   f"'Desktop development with C++', or set {ENV_VCVARS} to the full path of vcvars64.bat",
                                   DUT_BUILD_FAILED)
            self.rec["compiler"] = self.tc.describe()
            if self.ih is not None:
                copies = modified_interface_copies(self.ih, self.headers)
                if copies:
                    return self.finish(STATUS_INTERFACE_FAILED,
                                       f"interface check failed: {_posix(copies[0])} carries the include guard of the "
                                       f"platform interface header {self.ih.name} but differs from it in code; the build "
                                       f"force-includes the platform header, so make the copy identical or remove it",
                                       DUT_INTERFACE)
            self.tmp = Path(tempfile.mkdtemp(prefix=".dut_build_tmp_", dir=str(self.out_dir)))
            ok, diags, objs = self.compile_all(True, self.tmp / "obj")
            self.note_own_warnings()
            if not ok:
                return self.finish(*self.classify_compile_failure(diags))
            problem = self.own_entry_problem() or self.check_entry_defined(objs)
            if problem:
                return self.finish(*problem)
            self.rec["internal_state"] = self.find_internal_state(objs)
            for check in (self.check_optional_entries, self.write_export_file):
                problem = check()
                if problem:
                    return self.finish(*problem)
            if self.ih is not None:
                problem = self.interface_probe()
                if problem:
                    return self.finish(*problem)
            link_dir = self.tmp / "link"
            link_dir.mkdir()
            tmp_dll = link_dir / self.dll_path.name
            rc, out = self.run_tool([self.tc.cl, "/nologo", *objs, f"/Fe{tmp_dll}", *self.link_flags], link_dir, "link")
            if rc != 0 or not tmp_dll.is_file() or tmp_dll.stat().st_size == 0:
                return self.finish(*self.classify_link_failure(out, objs))
            problem = self.check_dll(tmp_dll)
            if problem:
                return self.finish(*problem)
            state = self.rec["internal_state"] or {}
            for key in self.optional:
                symbol = OPTIONAL_ENTRIES[key]["symbol"]
                if symbol not in self.exports:
                    hint = f"; list it in the export file {self.df.name}" if self.df else ""
                    return self.finish(STATUS_INTERFACE_FAILED, f"interface check failed: the DLL does not export the "
                                       f"{key} entry {symbol} (exports: {', '.join(self.exports) or 'none'}){hint}",
                                       DUT_INTERFACE)
            self.record_fault_entries()
            note = internal_state_note(state, where="build")
            if note:
                self.notes.append(note)
            data = tmp_dll.read_bytes()
            self.rec["dll"] = {"path": _posix(self.dll_path), "sha256": _sha256_bytes(data), "size": len(data),
                               "machine": PE_MACHINES.get(self.machine, hex(self.machine)), "exports": self.exports}
            sig = (f"defined with the signature of {self.ih.name} and exported" if self.ih is not None
                   else "exported (signature not checked: no interface header)")
            result = self.finish(STATUS_OK, f"built {self.dll_path.name} from {len(self.sources)} source file(s) with "
                                 f"cl {self.tc.version}; {self.entry} is {sig}", None, dll=self.dll_path)
            try:
                for ext in (".lib", ".exp"):
                    side = link_dir / f"{self.name}{ext}"
                    if side.is_file():
                        os.replace(side, self.out_dir / side.name)
                os.replace(tmp_dll, self.dll_path)
            except OSError as e:
                self.rec["dll"] = None
                _try_unlink(self.dll_path)
                return self.finish(STATUS_BUILD_FAILED, f"build failed: the new DLL could not be moved to "
                                   f"{_posix(self.dll_path)} ({e.strerror or e})", DUT_BUILD_FAILED)
            return result
        except Exception as e:  # noqa: BLE001 - an internal error must still leave a record, never a DLL
            self.log.append(traceback.format_exc())
            self.rec["dll"] = None
            _try_unlink(self.dll_path)
            return self.finish(STATUS_BUILD_FAILED, f"build failed: internal error of the DUT builder "
                               f"({type(e).__name__}: {e})", DUT_BUILD_FAILED)
        finally:
            if self.tmp is not None:
                shutil.rmtree(self.tmp, ignore_errors=True)


def build_dut(sources: Sequence[Union[str, Path]], include_dirs: Sequence[Union[str, Path]], out_dir: Union[str, Path], *,
              name: str = DEFAULT_NAME, entry: str = DEFAULT_ENTRY,
              interface_header: Union[str, Path, None] = DEFAULT_INTERFACE_HEADER,
              def_file: Union[str, Path, None] = DEFAULT_DEF_FILE,
              flags: Union[str, Sequence[str], None] = None,
              warn_only: Union[str, Path, None] = None) -> BuildResult:
    """Build ``sources`` into ``<out_dir>/<name>.dll`` under the platform rules (module docstring).

    ``include_dirs`` are searched in order; the folder of ``interface_header`` is appended so that sources
    including the contract header by name compile without their own copy. ``flags`` replaces the optimisation
    flags (default ``/O2 /fp:precise``); the warning, language, force-include and output flags are fixed.
    ``interface_header=None`` skips the signature check (refused for the v2 entry ``bms_dut_step_v2``, which is
    always checked against the platform header), ``def_file=None`` links without a .def file. Always writes
    ``<out_dir>/build_record.json``; returns a :class:`BuildResult` (``dll`` only when ``status == "ok"``). Raises
    ValueError for bad arguments (name, entry, flags, an output path that exists and is not a folder) before the
    output folder is touched.

    ``warn_only`` is for the build of firmware with a drafted adapter only (bms_core.adapter_ai names it): the folder
    of the firmware's own files. A source under it is compiled without ``/WX`` and its warnings are counted in the
    block ``warn_only`` of the record (module docstring, :func:`warn_only_note`). None, the default, is every other
    build: all sources with ``/WX``, and a record without that block.
    """
    stem = _check_name(name)
    if not re.fullmatch(r"[A-Za-z_]\w*", entry or ""):
        raise ValueError(f"entry must be a C identifier, got {entry!r}")
    if interface_header is None and entry == DEFAULT_ENTRY:
        raise ValueError(f"the v2 entry {DEFAULT_ENTRY} is always built against the platform interface header "
                         f"{_posix(DEFAULT_INTERFACE_HEADER)} (its signature check); interface_header=None is only "
                         f"for other entries")
    opt = _opt_flags(flags)
    if warn_only is not None and not Path(warn_only).is_dir():
        raise ValueError(f"warn_only names the folder of the firmware's own files; {_posix(warn_only)} is no folder")
    out = Path(os.path.abspath(out_dir))
    if out.exists() and not out.is_dir():
        raise ValueError(f"the output folder {_posix(out)} exists and is not a folder")
    out.mkdir(parents=True, exist_ok=True)
    with _out_dir_lock(out):
        return _Builder(sources, include_dirs, out, stem, entry, interface_header, def_file, opt, warn_only=warn_only).run()


def warn_only_note(record: Optional[dict], *, files: int = 6) -> Optional[str]:
    """What a build record says about the warnings in the firmware's own files of an adapter build (its block
    ``warn_only``), as sentences for a person: how many, of which codes, in which files (at most ``files`` of them by
    name), and which of them to read first. None for a build without such files and for one whose files gave no
    warning."""
    block = (record or {}).get("warn_only")
    if not isinstance(block, dict) or not block.get("warnings"):
        return None
    n = int(block["warnings"])
    codes = ", ".join(f"{c} x{k}" for c, k in (block.get("by_code") or {}).items())
    named = [f"{Path(str(f.get('path'))).name} {f.get('warnings')}" for f in block.get("by_file") or []]
    where = ", ".join(named[:files]) + (f" and {len(named) - files} more file(s)" if len(named) > files else "")
    text = (f"The firmware's own files gave {n} compiler warning{'' if n == 1 else 's'} ({codes}; {where}). In the build "
            "of an adapter they are counted and do not stop the build, because the firmware is under test as it is. The "
            "drafted files and the platform part were compiled with warnings as errors.")
    first = block.get("read_first") or {}
    if first:
        text += (f" Read these in build.log before anything else: {', '.join(f'{c} x{k}' for c, k in first.items())}. There "
                 "the compiler guessed a declaration or a type, a pointer does not fit an integer of the PC, or a value is "
                 "used before it is set: such a warning can change what the firmware does on the PC.")
    return text


# ---------------------------------------------------------------------------------------------- record checks
def read_build_record(dll: Union[str, Path]) -> Optional[dict]:
    """The build_record.json next to ``dll`` (None when absent). Raises ValueError when it is not valid JSON."""
    p = Path(dll).parent / RECORD_NAME
    if not p.is_file():
        return None
    try:
        rec = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise ValueError(f"{p} is not a readable JSON build record ({e})") from e
    if not isinstance(rec, dict):
        raise ValueError(f"{p} is not a JSON object")
    return rec


def record_names_dll(rec: dict, dll: Path) -> bool:
    """True when the record describes this DLL (same file name), whatever the folder it was moved to."""
    d = rec.get("dll")
    if isinstance(d, dict) and d.get("path"):
        return Path(str(d["path"])).name.lower() == dll.name.lower()
    if rec.get("name"):
        return str(rec["name"]).lower() == dll.stem.lower()
    return any(Path(str(a.get("path", ""))).name.lower() == dll.name.lower()
               for a in rec.get("artifacts", []) if isinstance(a, dict))


def legacy_record_sha256(rec: dict, dll: Path) -> Optional[str]:
    """SHA-256 a record written by the build script before 2026-11-06 (no 'status', 'artifacts' list) gives for
    this DLL, or None."""
    if "status" in rec:
        return None
    for a in rec.get("artifacts", []) or []:
        if isinstance(a, dict) and Path(str(a.get("path", ""))).name.lower() == dll.name.lower():
            return a.get("sha256")
    return None


def stale_build_inputs(rec: dict) -> tuple[list[str], list[str]]:
    """(changed, missing) input files of a build record: the sources, the headers the compiler opened and the interface
    header whose content today differs from the SHA-256 recorded at the build, and the ones that no longer exist (not
    checked). A DLL with a changed input was built from older code than the sources on disk."""
    items = []
    for key in ("sources", "included_headers"):
        items += [it for it in rec.get(key) or [] if isinstance(it, dict)]
    iface = rec.get("interface")
    if isinstance(iface, dict) and iface.get("header"):
        items.append({"path": iface.get("header"), "sha256": iface.get("sha256")})
    changed, missing, seen = [], [], set()
    for it in items:
        if not it.get("path") or not it.get("sha256"):
            continue
        p = Path(str(it["path"]))
        key = os.path.normcase(os.path.normpath(str(p)))
        if key in seen:
            continue
        seen.add(key)
        if not p.is_file():
            missing.append(_posix(p))
        elif (_sha256_file(p) or "").lower() != str(it["sha256"]).lower():
            changed.append(_posix(p))
    return changed, missing


def _record_dll_name(rec: dict) -> Optional[str]:
    d = rec.get("dll")
    if isinstance(d, dict) and d.get("path"):
        return Path(str(d["path"])).name
    return f"{rec['name']}.dll" if rec.get("name") else None


def check_build_record(dll: Union[str, Path], sha256: str) -> tuple[bool, str, Optional[str], Optional[dict]]:
    """(ok, reason, reason_code, record) for a DLL whose content has the given SHA-256 (strict rule of
    :func:`verify_build_record`; reason_code is None when ok)."""
    dll = Path(dll)
    try:
        rec = read_build_record(dll)
    except ValueError as e:
        return False, str(e), DUT_RECORD_MISMATCH, None
    if rec is None:
        return (False, f"no {RECORD_NAME} next to {_posix(dll)}: the DLL's provenance is unknown (build it with "
                f"tools/build_dut_dll.ps1 or bms_core.dut_build)", DUT_RECORD_MISMATCH, None)
    if not record_names_dll(rec, dll):
        other = _record_dll_name(rec)
        if "status" in rec and other:
            return (False, f"the last build in this folder made {other}, not {dll.name}: {dll.name} is left over from an "
                    f"earlier build (rebuild it)", DUT_RECORD_MISMATCH, rec)
        return False, f"the {RECORD_NAME} next to {dll.name} describes another DLL", DUT_RECORD_MISMATCH, rec
    status = rec.get("status")
    if status is None:
        return (False, f"the {RECORD_NAME} next to {dll.name} was written by an older build script (no status); "
                f"rebuild with tools/build_dut_dll.ps1", DUT_RECORD_MISMATCH, rec)
    if status != STATUS_OK:
        code = DUT_INTERFACE if status == STATUS_INTERFACE_FAILED else DUT_BUILD_FAILED
        return (False, f"the last build of {dll.name} failed ({status}: {rec.get('reason', 'no reason recorded')}); "
                f"this DLL is left over from an earlier build", code, rec)
    want = (rec.get("dll") or {}).get("sha256")
    if not want:
        return False, f"the {RECORD_NAME} next to {dll.name} has no DLL hash", DUT_RECORD_MISMATCH, rec
    if want.lower() != sha256.lower():
        return (False, f"{dll.name} (sha256 {sha256[:12]}...) is not the DLL its build record describes "
                f"(sha256 {want[:12]}...): it was replaced or modified after the build", DUT_RECORD_MISMATCH, rec)
    changed, _missing = stale_build_inputs(rec)
    if changed:
        names = ", ".join(Path(c).name for c in changed[:3]) + (f" and {len(changed) - 3} more" if len(changed) > 3 else "")
        return (False, f"{dll.name} was built from older code: {names} changed after the build "
                f"({rec.get('created_utc', '?')}); rebuild it", DUT_RECORD_MISMATCH, rec)
    return True, f"build record ok (built {rec.get('created_utc', '?')}, sha256 {sha256[:12]}...)", None, rec


def verify_build_record(dll: Union[str, Path]) -> tuple[bool, str]:
    """(ok, reason): the build_record.json next to ``dll`` exists, describes this DLL, has status ok, its dll.sha256
    equals the SHA-256 of the file now on disk, and its recorded sources and opened headers are unchanged. When the DLL
    is missing, the reason quotes the record of its folder (e.g. the failed last build)."""
    dll = Path(dll)
    try:
        data = dll.read_bytes()
    except OSError as e:
        why = f"DUT DLL not readable: {_posix(dll)} ({e.strerror or e})"
        try:
            rec = read_build_record(dll)
        except ValueError:
            rec = None
        if isinstance(rec, dict) and "status" in rec:
            status = rec.get("status")
            if not record_names_dll(rec, dll):
                why = f"no DLL at {_posix(dll)}: the last build in this folder made {_record_dll_name(rec) or 'another DLL'}"
            elif status != STATUS_OK:
                why = (f"no DLL at {_posix(dll)}: the last build in this folder ended with {status}: "
                       f"{rec.get('reason') or 'no reason recorded'}")
            else:
                why = f"no DLL at {_posix(dll)}, although its build record says ok: the DLL was deleted after the build (rebuild it)"
        return False, why
    ok, reason, _code, _rec = check_build_record(dll, _sha256_bytes(data))
    return ok, reason


# ---------------------------------------------------------------------------------------------- a whole workspace
#: Vendor libraries by the names of their headers (2026-11-30): (name, the headers of its API, the headers that a tool of
#: the vendor generates or that a project writes for itself, or None). The patterns ignore case. A header with the name
#: of an API header is where :func:`vendor_library` starts to look for the library of an uploaded workspace, once the
#: workspace holds two API headers of different names of that library. A generated or configuration header holds the
#: project's own choices (its pins, clocks, driver instances and settings) and stays with the firmware: the search
#: never enters it, a build of the firmware needs it, and some tools put it into a build folder (Code Composer Studio
#: writes ti_msp_dl_config.h to Debug). Both kinds name the library of a header that a copy does not hold
#: (bms_core.adapter_intake.library_scan).
VENDOR_LIBRARIES = (
    ("STM32 HAL", r"^stm32\w*_hal(_\w+)?\.h$|^stm32\w+xx\.h$", None),
    ("STM32 LL", r"^stm32\w*_ll_\w+\.h$", None),
    ("STM32 USB library", r"^usbd_(core|def|ioreq|ctlreq)\.h$|^usbh_(core|def|ioreq|ctlreq|pipes)\.h$", None),
    ("Infineon HAL (cyhal)", r"^cyhal(_\w+)?\.h$|^cybsp(_\w+)?\.h$|^cy_retarget_io\.h$", None),
    ("Infineon PDL", r"^cy_pdl\.h$|^cy_(gpio|scb\w*|sysclk|syslib|sysint|syspm|tcpwm\w*|sar\w*|canfd|device\w*)\.h$", None),
    ("Renesas FSP", r"^bsp_api\.h$|^r_\w+\.h$", r"^hal_data\.h$|^common_data\.h$"),
    ("NXP MCUXpresso SDK", r"^fsl_\w+\.h$", None),
    ("TI DriverLib", r"^driverlib\.h$|^dl_\w+\.h$", r"^ti_msp_dl_config\.h$"),
    ("Microchip (Harmony or MCC)", r"^plib_\w+\.h$", r"^definitions\.h$|^mcc\.h$"),
    ("Zephyr", r"^zephyr\.h$", None),
    ("FreeRTOS", r"^freertos\.h$|^task\.h$|^queue\.h$|^semphr\.h$|^timers\.h$", r"^freertosconfig\.h$"),
    ("CMSIS-RTOS", r"^cmsis_os2?\.h$", None),
    ("CMSIS core", r"^core_cm\w+\.h$|^cmsis_(compiler|gcc|version)\.h$", None),
)
_LIBRARY_API = tuple((name, re.compile(api, re.I)) for name, api, _generated in VENDOR_LIBRARIES)
_LIBRARY_OWN = tuple(re.compile(generated, re.I) for _name, _api, generated in VENDOR_LIBRARIES if generated)
#: the files a listing of a folder reads at most (a workspace with its vendor library), and the C text in which a
#: vendor library is looked for at most
MAX_FOLDER_FILES = 20000
MAX_LIBRARY_SEARCH_BYTES = 256 * 1024 * 1024
#: a definition of a function a firmware starts in (bms_core.adapter_surface.ENTRY_FUNCTIONS), with its body; the
#: return type may stand on the line before the name
_START_DEFINITION_RE = re.compile(r"(?m)^[ \t]*(?:int|void)\s+(?:main|hal_entry)\s*\([^;{]*\)\s*\{")
_COMMENT_OR_LITERAL_RE = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', re.S)
_INCLUDE_NAME_RE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*[<"]([^>"\n]+)[>"]', re.M)
_COPY_WHY = "a copy of {} (the same name and bytes), as a build of the vendor's tools makes one"


def _comments_blanked(text: str) -> str:
    """``text`` with its comments blanked (a comment over several lines keeps its line breaks) and its string and
    character literals kept. One regular expression, so that the tens of megabytes of a vendor library take seconds."""
    def blank(m: "re.Match") -> str:
        s = m.group(0)
        if s[0] in "\"'":
            return s
        return "\n" * s.count("\n") if "\n" in s else " "
    return _COMMENT_OR_LITERAL_RE.sub(blank, text)


def vendor_library(files: dict, *, entry: str = DEFAULT_ENTRY) -> dict:
    """The files of an uploaded workspace that belong to its vendor library, by a rule whose only knowledge of a vendor
    is the names of the headers in VENDOR_LIBRARIES; the rest is read from the ``#include`` lines (2026-11-30).
    ``files`` maps the relative POSIX path of every .c and .h file to its bytes (or to its text, which is then taken as
    UTF-8). Returns::

        {"files": {path: why},                    # every file left out, with the reason
         "folders": [{"path", "files", "why"}],   # the same as the largest folders left out whole (the path ends with
                                                  # "/") and the files left out alone
         "libraries": [name, ...],                # the libraries whose API headers the workspace holds
         "kept_because": sentence or None,        # why nothing was left out although a library is there
         "notes": [sentence, ...]}                # only when files are left out

    1. A library is there when the workspace holds two API headers of it with different names (one header with the
       name of an API header can be the firmware's own, a fake for a host build for example).
    2. The firmware's side starts in the folders of the .c files that define ``main`` or ``hal_entry`` (the main
       folders). The headers they include, the headers those headers include, and the sources that pair with or
       include such a header join it round by round. A source pairs with the header of its name in the nearest folder.
    3. The library's side starts at the API headers of the libraries that are there, outside the main folders, and
       follows their ``#include`` lines. It never enters a main folder, a generated or configuration header of the
       table, a header that pairs with a source of a main folder and lies near it (``Core/Inc/main.h`` of
       ``Core/Src/main.c``), nor a header that a source of a main folder includes by a name that is no API name. A
       source outside the main folders that pairs with a library header, or that pairs with none, lies next to a
       library header and includes only library headers, is a source of the library, and what it includes joins it.
    4. The largest folders that hold a file of the library and none of the firmware's side are left out whole. A
       folder that holds both stays as it is.
    5. A file outside the main folders with the name and the bytes of a file of a main folder is left out as a copy of
       it: a build of the vendor's tools copies its generated files into a build folder, and two copies of a source
       would define everything twice.
    6. Nothing is left out when no .c file defines ``main`` or ``hal_entry``, or when a file defines the platform's
       ``entry`` (firmware written for the platform). Nothing is left out as the library when no source of the library
       is among the files of step 4.

    An ``#include`` is resolved as a compiler finds it: next to the including file, else by the end of the path it
    names, else by the file name alone; of several candidates the nearest one counts. Pure: nothing is read or
    written."""
    paths = sorted(files)
    raw = {p: files[p] if isinstance(files[p], (bytes, bytearray)) else str(files[p]).encode("utf-8", "surrogateescape")
           for p in paths}
    texts = {p: raw[p].decode("utf-8", "surrogateescape") for p in paths}
    result: dict = {"files": {}, "folders": [], "libraries": [], "kept_because": None, "notes": []}
    folder = {p: p.rpartition("/")[0] for p in paths}
    parts = {p: folder[p].split("/") if folder[p] else [] for p in paths}
    name = {p: p.rpartition("/")[2].lower() for p in paths}

    def api_of(p: str) -> Optional[str]:
        return next((lib for lib, rx in _LIBRARY_API if rx.match(name[p])), None)

    def own(p: str) -> bool:
        return any(rx.match(name[p]) for rx in _LIBRARY_OWN)

    names_of: dict = {}
    for p in paths:
        if p.lower().endswith(".h") and api_of(p):
            names_of.setdefault(api_of(p), set()).add(name[p])
    present = {lib for lib, names in names_of.items() if len(names) >= 2}
    result["libraries"] = [lib for lib, _rx in _LIBRARY_API if lib in present]
    plain = {p: _comments_blanked(texts[p]) for p in paths}
    starts = [p for p in paths if p.lower().endswith(".c") and _START_DEFINITION_RE.search(plain[p])]
    if not starts:
        result["kept_because"] = "no .c file defines main() or hal_entry()"
        return result
    if any(entry in texts[p] and find_symbol_uses(texts[p], entry)["definitions"] for p in paths):
        result["kept_because"] = f"a file defines {entry}, as firmware written for the platform does"
        return result
    mains = {folder[p] for p in starts}

    def ancestors(p: str) -> list:
        return ["/".join(parts[p][:k]) for k in range(len(parts[p]) + 1)]

    def shared(a: list, b: list) -> int:
        k = 0
        while k < len(a) and k < len(b) and a[k].lower() == b[k].lower():
            k += 1
        return k

    def nearest(p: str, candidates: list) -> list:
        if len(candidates) <= 1:
            return list(candidates)
        best = max(shared(parts[p], parts[q]) for q in candidates)
        return [q for q in candidates if shared(parts[p], parts[q]) == best]

    # step 5: the copies a build made of the files of a main folder (compared byte for byte)
    digest = {p: hashlib.sha256(raw[p]).hexdigest() for p in paths}
    originals: dict = {}
    for p in paths:
        if folder[p] in mains:
            originals.setdefault((name[p], digest[p]), p)
    copies = {p: originals[(name[p], digest[p])] for p in paths
              if folder[p] not in mains and (name[p], digest[p]) in originals}
    rest = [p for p in paths if p not in copies]
    by_path = {p.lower(): p for p in rest}
    by_name: dict = {}
    for p in rest:
        by_name.setdefault(name[p], []).append(p)

    def resolve(includer: str, written: str) -> list:
        target = written.strip().replace("\\", "/")
        joined = posixpath.normpath(posixpath.join(folder[includer], target)) if target else ""
        if joined.lower() in by_path:
            return [by_path[joined.lower()]]
        tail = [x for x in target.split("/") if x not in ("", ".", "..")]
        if not tail:
            return []
        candidates = by_name.get(tail[-1].lower(), [])
        end = "/".join(tail).lower()
        by_end = [q for q in candidates if q.lower() == end or q.lower().endswith("/" + end)]
        return nearest(includer, by_end or candidates)

    inc = {}
    for p in rest:
        found: list = []
        for written in _INCLUDE_NAME_RE.findall(plain[p]):
            found += [q for q in resolve(p, written) if q != p and q not in found]
        inc[p] = found
    sources = [p for p in rest if p.lower().endswith(".c")]
    pair = {c: nearest(c, by_name.get(name[c][:-2] + ".h", [])) for c in sources}
    top = parts[rest[0]] if rest else []
    for p in rest:                                    # the folder that every file shares
        top = top[:shared(top, parts[p])]

    def near(a: str, b: str) -> bool:                 # in folders that share more than the folder of every file
        return shared(parts[a], parts[b]) > len(top)

    blocked = {h for c in sources if folder[c] in mains for h in pair[c] if near(c, h) or folder[h] in mains}
    blocked |= {h for c in sources if folder[c] in mains for h in inc[c] if h.lower().endswith(".h") and not api_of(h)}
    # step 3: the library's side, with the names of the libraries it was reached from
    lib_h: set = set()
    lib_c: set = set()
    lib_of: dict = {}
    why: dict = {}
    todo = []
    for h in rest:
        named = api_of(h) if h.lower().endswith(".h") else None
        if named in present and folder[h] not in mains and h not in blocked:
            todo.append((h, frozenset([named]), f"has the name of an API header of {named}"))
    while True:
        while todo:
            h, libs, reason = todo.pop()
            if not h.lower().endswith(".h") or folder[h] in mains or h in blocked or own(h):
                continue
            if h in lib_h:
                if not libs <= lib_of[h]:
                    lib_of[h] |= libs
                    todo += [(q, libs, f"included by {h}") for q in inc[h]]
                continue
            lib_h.add(h)
            lib_of[h] = set(libs)
            why[h] = reason
            todo += [(q, libs, f"included by {h}") for q in inc[h]]
        grown = False
        lib_folders = {folder[h] for h in lib_h}
        for c in sources:
            if c in lib_c or folder[c] in mains:
                continue
            if pair[c]:
                hit = [h for h in pair[c] if h in lib_h]
                taken = bool(hit)
            else:
                hit = [q for q in inc[c] if q in lib_h]
                taken = bool(inc[c]) and len(hit) == len(inc[c]) and folder[c] in lib_folders
            if taken:
                lib_c.add(c)
                lib_of[c] = set().union(*(lib_of[h] for h in hit))
                why[c] = (f"a source of the library (it pairs with {hit[0]})" if pair[c] else
                          "a source of the library (it lies next to the library's headers and includes only them)")
                todo += [(q, frozenset(lib_of[c]), f"included by {c}") for q in inc[c]]
                grown = True
        if not grown and not todo:
            break
    # step 2: the firmware's side
    user_c = {c for c in sources if folder[c] in mains}
    user_h = set(blocked)
    while True:
        before = len(user_c) + len(user_h)
        for x in sorted(user_c | user_h):
            user_h.update(h for h in inc[x] + pair.get(x, []) if h.lower().endswith(".h") and h not in lib_h)
        user_c |= {c for c in sources if c not in lib_c and any(h in user_h for h in inc[c] + pair[c])}
        if len(user_c) + len(user_h) == before:
            break
    user = user_c | user_h | {p for p in rest if folder[p] in mains}
    # step 4: the largest folders with a file of the library and none of the firmware's side
    has_user: set = set()
    has_lib: set = set()
    for p in user:
        has_user.update(ancestors(p))
    for p in lib_h | lib_c:
        has_lib.update(ancestors(p))
    roots = sorted(d for d in has_lib - has_user if d.rpartition("/")[0] in has_user)
    out = {p: why.get(p) or f"in the folder {d} of the library" for d in roots for p in rest
           if folder[p] == d or folder[p].startswith(d + "/")}
    if not any(p in lib_c for p in out):
        if present:
            result["kept_because"] = "no source of the library lies in a folder without the firmware's files"
        out = {}
    left = {**out, **{p: _COPY_WHY.format(original) for p, original in copies.items()}}
    result["files"] = dict(sorted(left.items()))
    if not left:
        return result
    # the rows of a person's list: the largest folders left out whole, then the files left out alone
    kept_anc: set = set()
    left_anc: set = set()
    for p in paths:
        (left_anc if p in left else kept_anc).update(ancestors(p))
    rows, covered = [], set()
    for d in sorted(x for x in left_anc - kept_anc if x.rpartition("/")[0] in kept_anc):
        members = [p for p in left if folder[p] == d or folder[p].startswith(d + "/")]
        covered.update(members)
        libs = sorted(set().union(*(lib_of.get(p, set()) for p in members)))
        said = ([f"a folder of the vendor library ({', '.join(libs)})"] if libs else
                ["a folder of the vendor library"] if any(p in out for p in members) else [])
        if any(p in copies for p in members):
            said.append("copies a build made of files of the firmware")
        rows.append({"path": d + "/", "files": len(members), "why": "; ".join(said)})
    rows += [{"path": p, "files": 1, "why": left[p]} for p in sorted(set(left) - covered)]
    result["folders"] = rows
    if len(starts) > 1:
        result["notes"].append(f"{len(starts)} files define main() or hal_entry() ({', '.join(starts[:4])}"
                               f"{', ...' if len(starts) > 4 else ''}): the folders of all of them counted as the "
                               "firmware's when its vendor library was looked for")
    in_mains: dict = {}
    for q in paths:
        if folder[q] in mains:
            in_mains.setdefault(name[q], q)
    for p in sorted(p for p in paths if p.lower().endswith(".c") and p not in left and folder[p] not in mains):
        twin = in_mains.get(name[p])
        if twin is not None:
            result["notes"].append(f"{p} has the name of {twin} but other bytes: both are built (a stale copy of a "
                                   "build folder would define its functions twice)")
    return result


def _folder_listing(root: Path, max_files: int) -> tuple:
    """(.c files, .h files, other files, stopped) under ``root`` in the order of the walk: hidden folders (a name that
    starts with '.') and __pycache__ are not searched, and at most ``max_files`` files of any kind are listed
    (``stopped``: there are more)."""
    c_files, h_files, ignored, count = [], [], [], 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d != "__pycache__")
        for fn in sorted(filenames):
            count += 1
            if count > max_files:
                return c_files, h_files, ignored, True
            p = Path(dirpath) / fn
            ext = p.suffix.lower()
            (c_files if ext == ".c" else h_files if ext == ".h" else ignored).append(p)
    return c_files, h_files, ignored, False


_NO_LIBRARY = {"files": {}, "folders": [], "libraries": [], "kept_because": None, "notes": []}


def _listing_bytes(paths: list, stopped: bool) -> tuple:
    """(the bytes of the .c and .h files ``paths`` {Path: bytes} when a vendor library is looked for in them, else
    None; the sentence why it is not, or None). It is not looked for in a listing that stopped, nor in more C text than
    MAX_LIBRARY_SEARCH_BYTES: the sizes are read first, so that no more than that is held in memory."""
    if stopped:
        return None, None
    total = sum(p.stat().st_size for p in paths)
    if total > MAX_LIBRARY_SEARCH_BYTES:
        return None, (f"the .c and .h files hold {total // 2 ** 20} MB, more than the "
                      f"{MAX_LIBRARY_SEARCH_BYTES // 2 ** 20} MB in which a vendor library is looked for")
    return {p: p.read_bytes() for p in paths}, None


def _library_of_listing(root: Path, blobs: dict, entry: str) -> tuple:
    """(:func:`vendor_library` of the .c and .h files ``blobs`` {Path: bytes} under ``root``, its notes)."""
    found = vendor_library({p.relative_to(root).as_posix(): b for p, b in blobs.items()}, entry=entry)
    notes = list(found["notes"])
    if found["files"]:
        copies = sum(1 for w in found["files"].values() if w.startswith("a copy of "))
        shown = [r["path"] for r in found["folders"]]
        what = (f"{len(found['files']) - copies} file(s) of a vendor library" if copies < len(found["files"]) else "") + \
            (" and " if 0 < copies < len(found["files"]) else "") + (f"{copies} build cop{'y' if copies == 1 else 'ies'}" if copies else "")
        notes.insert(0, f"{what} left out ({', '.join(shown[:3])}{', ...' if len(shown) > 3 else ''}): the build uses the "
                        "firmware's own files, and an adapter stands in for the library (vendor_library lists every file "
                        "with the reason)")
    return found, notes


def firmware_texts(folder: Union[str, Path], *, entry: str = DEFAULT_ENTRY, max_files: int = MAX_FOLDER_FILES) -> dict:
    """{relative path: text} of the .c and .h files of a firmware folder that its build uses, in the order of their
    paths: the files :func:`describe_folder` lists, so a vendor library that a workspace brings is not among them.
    Bytes that are not UTF-8 are replaced and every line ends with '\\n'. ValueError for a folder with more than
    ``max_files`` files or more C text than MAX_LIBRARY_SEARCH_BYTES, whose files could not all be read."""
    root = Path(os.path.abspath(folder))
    c_files, h_files, _ignored, stopped = _folder_listing(root, max_files)
    if stopped:
        raise ValueError(f"{root.as_posix()} holds more than {max_files} files: give the folder of one firmware project")
    blobs, too_big = _listing_bytes(c_files + h_files, stopped)
    if blobs is None:
        raise ValueError(f"{root.as_posix()}: {too_big}; give the folder of one firmware project")
    library, _notes = _library_of_listing(root, blobs, entry)
    out = {}
    for p in sorted(blobs):
        rel = p.relative_to(root).as_posix()
        if rel not in library["files"]:
            out[rel] = _normalise_newlines(blobs[p].decode("utf-8", errors="replace"))
    return out


# ---------------------------------------------------------------------------------------------- describe
def describe_folder(folder: Union[str, Path], *, entry: str = DEFAULT_ENTRY, max_files: int = MAX_FOLDER_FILES) -> dict:
    """Propose a DUT descriptor for a folder of C sources and headers.

    Returns a dict whose keys ``name``, ``entry``, ``sources`` and ``include_dirs`` form the proposed descriptor
    (also given alone as ``descriptor``, with ``descriptor_sha256``), plus ``folder``, ``files`` (every .c and
    .h with kind, size and sha256), ``ignored`` (every other file, not used), ``entry_defined`` (the entry is
    defined in code: a function body at file scope, not a declaration, a comment, a string or an '#if 0'
    branch), ``entry_definitions`` / ``entry_declarations`` / ``entry_mentions`` ({path, line} lists),
    ``entry_old_style_definitions`` (the definitions written in the old K&R style, which the build refuses),
    ``interface_copies`` (headers that carry the guard of the platform interface header but differ from it),
    ``host_hints`` (#include lines of MCU headers such as the STM32 HAL) and ``notes`` (English sentences).
    Hidden folders (starting with '.') are skipped, and at most ``max_files`` files are listed (a note says when the
    folder holds more). Raises FileNotFoundError when ``folder`` is not a folder.

    A folder that is a whole workspace of a vendor's tools (2026-11-30) brings the vendor's library with the firmware.
    :func:`vendor_library` finds it, and its files are in none of the keys above: ``vendor_library`` lists each of them
    ({path, why}), ``vendor_library_folders`` the folders left out whole (relative paths), and a note says it. An
    adapter stands in for that library, so the descriptor, the hashes of the firmware and what a draft sends are those
    of the firmware's own files.
    """
    root = Path(os.path.abspath(folder))
    if not root.is_dir():
        raise FileNotFoundError(f"not a folder: {root}")
    c_files, h_files, ignored, stopped = _folder_listing(root, max_files)
    blobs, too_big = _listing_bytes(c_files + h_files, stopped)
    if blobs is None:
        library, library_notes = _NO_LIBRARY, ([too_big] if too_big else [])
    else:
        library, library_notes = _library_of_listing(root, blobs, entry)
    if library["files"]:
        kept = {p for p in blobs if p.relative_to(root).as_posix() not in library["files"]}
        c_files = [p for p in c_files if p in kept]
        h_files = [p for p in h_files if p in kept]
    files, defs, decls, mentions, hints, olds = [], [], [], [], [], []
    for p in c_files + h_files:
        data = blobs[p] if blobs is not None else p.read_bytes()
        files.append({"path": _posix(p), "kind": "source" if p.suffix.lower() == ".c" else "header",
                      "size": len(data), "sha256": _sha256_bytes(data)})
        text = data.decode("utf-8", errors="replace")
        uses = find_symbol_uses(text, entry)
        defs += [{"path": _posix(p), "line": ln} for ln in uses["definitions"]]
        decls += [{"path": _posix(p), "line": ln} for ln in uses["declarations"]]
        mentions += [{"path": _posix(p), "line": ln} for ln in uses["mentions"]]
        olds += [{"path": _posix(p), "line": ln} for ln in uses["old_style"]]
        hints += [{"path": _posix(p), "line": ln, "include": inc} for ln, inc in _host_hints(text)]
    include_dirs = sorted({h.parent for h in h_files}, key=lambda d: _posix(d).lower())
    descriptor = {"name": root.name, "entry": entry, "sources": [_posix(p) for p in c_files],
                  "include_dirs": [_posix(d) for d in include_dirs]}
    copies = [_posix(p) for p in modified_interface_copies(DEFAULT_INTERFACE_HEADER, h_files)] \
        if entry == DEFAULT_ENTRY and DEFAULT_INTERFACE_HEADER.is_file() else []
    notes = []
    if not c_files:
        notes.append("no .c file found: there is nothing to build")
    if not defs:
        where = []
        if decls:
            where.append(f"declared in {len(decls)} place(s)")
        if mentions:
            where.append(f"mentioned in {len(mentions)} comment, string or dead-code line(s)")
        notes.append(f"{entry} is not defined in any file" + (f" ({', '.join(where)})" if where else "")
                     + f": the platform calls the DUT only through {entry}")
    elif len(defs) > 1:
        notes.append(f"{entry} is defined {len(defs)} times: the link will fail unless only one of these files is built")
    if any(d["path"].lower().endswith(".h") for d in defs):
        notes.append(f"{entry} is defined in a header: every source that includes it gets its own copy")
    if olds and entry == DEFAULT_ENTRY:
        notes.append(f"{entry} is defined in the old (K&R) style, without a parameter type list ({olds[0]['path']} line "
                     f"{olds[0]['line']}): the build will report interface_failed; define it in prototype form with the "
                     f"parameter types of {DEFAULT_INTERFACE_HEADER.name}")
    for c in copies:
        notes.append(f"{c} carries the include guard of the platform interface header but differs from it: the "
                     f"build will report interface_failed")
    if hints:
        notes.append(f"{len(hints)} #include line(s) name MCU headers (for example {hints[0]['include']}); host builds "
                     f"need these stubbed or the files left out")
    notes += library_notes
    if stopped:
        notes.append(f"stopped after {max_files} files")
    return {**descriptor, "descriptor": dict(descriptor), "descriptor_sha256": descriptor_sha256(descriptor),
            "folder": _posix(root), "files": files, "ignored": [_posix(p) for p in ignored],
            "entry_defined": bool(defs), "entry_definitions": defs, "entry_declarations": decls,
            "entry_mentions": mentions, "entry_old_style_definitions": olds, "interface_copies": copies,
            "host_hints": hints, "notes": notes,
            "vendor_library": [{"path": _posix(root / rel), "why": why} for rel, why in library["files"].items()],
            "vendor_library_folders": library["folders"]}


def utf8_source_flags(files: Iterable[Union[str, Path]]) -> Optional[list[str]]:
    """The compiler flags for sources saved as UTF-8, for the ``flags`` of build_dut; None when its default flags fit.

    The compiler reads a file without a byte order mark in the code page of the system. On a Windows whose code page
    is not UTF-8 (949 for Korean), a UTF-8 file with a character outside ASCII, a comment in Korean for example, gives
    warning C4819, which the platform flags turn into an error. ``/utf-8`` names the encoding to the compiler.

    Returns the default optimisation flags plus ``/utf-8`` when at least one of ``files`` (the .c and .h files of a
    build) holds a byte outside ASCII and every one of them decodes as UTF-8. Returns None when every file is ASCII
    (the compiler needs no hint), when one of them is not UTF-8 (it is in another encoding, which ``/utf-8`` would
    turn into an error of its own) and when a file cannot be read. This function chooses flags only; build_dut
    builds with what it is given."""
    outside_ascii = False
    for f in files:
        try:
            raw = Path(f).read_bytes()
        except OSError:
            return None
        if raw.isascii():
            continue
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
        outside_ascii = True
    return [*DEFAULT_OPT_FLAGS, "/utf-8"] if outside_ascii else None


# ---------------------------------------------------------------------------------------------- unit test (CLI)
def build_and_run_unit_test(result: BuildResult, test_source: Union[str, Path], exe_name: str, *,
                            flags: Union[str, Sequence[str], None] = None) -> dict:
    """Compile the DUT sources of a successful build with a C test program (with ``main``) into
    ``<out_dir>/<exe_name>``, run it, and add ``unit_test`` to the build record. Used for the v1 example."""
    rec = result.record
    out_dir = result.record_path.parent
    exe = out_dir / exe_name
    _try_unlink(exe)
    info = {"source": _posix(Path(os.path.abspath(test_source))), "exe": _posix(exe), "sha256": None,
            "exit_code": None, "status": "not_run", "output_tail": ""}
    if not result.ok:
        info["status"] = "not_built"
    else:
        tc = get_toolchain()
        compile_flags = ["/nologo", *PLATFORM_FLAGS, *_opt_flags(flags)]
        if (rec.get("interface") or {}).get("header"):
            compile_flags.append(f"/FI{Path(rec['interface']['header'])}")
        incs = [a for d in rec.get("include_dirs", []) for a in ("/I", str(Path(d)))]
        srcs = [str(Path(s["path"])) for s in rec.get("sources", [])] + [str(Path(os.path.abspath(test_source)))]
        tmp = Path(tempfile.mkdtemp(prefix=".dut_build_tmp_", dir=str(out_dir)))
        try:
            tmp_exe = tmp / exe_name
            rc, out = _run([tc.cl, *compile_flags, *incs, *srcs, f"/Fe{tmp_exe}", f"/Fo{tmp}\\", "/link", "/Brepro"], tmp, tc.env)
            if rc != 0 or not tmp_exe.is_file():
                d = _first_problem(parse_diagnostics(out))
                info.update(status="build_failed", output_tail="\n".join(out.splitlines()[-20:]),
                            reason="unit test build failed: " + (english_diagnostic(d) if d else "see output"))
            else:
                os.replace(tmp_exe, exe)
                info["sha256"] = _sha256_file(exe)
                try:
                    p = subprocess.run([str(exe)], cwd=str(out_dir), capture_output=True, timeout=TOOL_TIMEOUT_S)
                    info["exit_code"] = p.returncode
                    info["output_tail"] = "\n".join(_decode(p.stdout + p.stderr).splitlines()[-20:])
                except subprocess.TimeoutExpired:
                    info["exit_code"] = -1
                    info["output_tail"] = f"timed out after {TOOL_TIMEOUT_S} s"
                info["status"] = "passed" if info["exit_code"] == 0 else "failed"
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    rec["unit_test"] = info
    _write_json_atomic(result.record_path, rec)
    return info


# ---------------------------------------------------------------------------------------------- CLI
def _arg_path_or_none(v: Optional[str]) -> Optional[Path]:
    return None if v is None or v.strip().lower() in ("", "none") else Path(v)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bms_core.dut_build",
                                 description="Build DUT sources into a Tier A DLL with an interface check and a build record.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build sources into <out>/<name>.dll and write <out>/build_record.json")
    b.add_argument("--source", action="append", required=True, help="C source file (repeat for several)")
    b.add_argument("--include", action="append", default=[], help="include folder (repeat for several)")
    b.add_argument("--out", required=True, help="output folder")
    b.add_argument("--name", default=DEFAULT_NAME, help="DLL base name (default %(default)s)")
    b.add_argument("--entry", default=DEFAULT_ENTRY, help="entry function (default %(default)s)")
    b.add_argument("--interface-header", default=str(DEFAULT_INTERFACE_HEADER), help="force-included contract header, or 'none'")
    b.add_argument("--def", dest="def_file", default=str(DEFAULT_DEF_FILE), help="export (.def) file, or 'none'")
    b.add_argument("--flags", default=" ".join(DEFAULT_OPT_FLAGS), help="optimisation flags (default %(default)s)")
    b.add_argument("--unit-test", help="C test program built with the sources and run after a successful build")
    b.add_argument("--unit-test-exe", default="unit_tests.exe", help="file name of the unit-test executable")
    b.add_argument("--json", action="store_true", help="print the whole build record")
    d = sub.add_parser("describe", help="propose a descriptor for a folder of .c/.h files (JSON)")
    d.add_argument("folder")
    d.add_argument("--entry", default=DEFAULT_ENTRY)
    v = sub.add_parser("verify", help="check a DLL against the build_record.json next to it")
    v.add_argument("dll")
    args = ap.parse_args(argv)

    if args.cmd == "describe":
        try:
            print(json.dumps(describe_folder(Path(args.folder), entry=args.entry), indent=2, ensure_ascii=False))
        except FileNotFoundError as e:
            print(f"ERROR: {e}")
            return 2
        return 0
    if args.cmd == "verify":
        ok, reason = verify_build_record(Path(args.dll))
        print(("OK: " if ok else "NOT OK: ") + reason)
        return 0 if ok else 3
    try:
        res = build_dut([Path(s) for s in args.source], [Path(i) for i in args.include], Path(args.out),
                        name=args.name, entry=args.entry, interface_header=_arg_path_or_none(args.interface_header),
                        def_file=_arg_path_or_none(args.def_file), flags=args.flags)
    except (ValueError, OSError) as e:          # bad arguments, or an output folder that cannot be made: usage error
        print(f"ERROR: {e}")
        return 2
    print(f"[{res.status}] {res.reason}")
    print(f"  record: {res.record_path}")
    rc = 0 if res.ok else 3
    if res.ok:
        print(f"  dll:    {res.dll}  sha256 {res.record['dll']['sha256']}")
        note = internal_state_note(res.record.get("internal_state"), where="build")
        if note:
            print(f"  {note}")
    elif res.log_tail:
        print("  log tail:\n    " + "\n    ".join(res.log_tail.splitlines()[-12:]))
    if args.unit_test:
        info = build_and_run_unit_test(res, Path(args.unit_test), args.unit_test_exe, flags=args.flags)
        print(f"  unit test {Path(args.unit_test).name}: {info['status']}" +
              (f" (exit {info['exit_code']})" if info.get("exit_code") is not None else "") +
              (f" - {info['reason']}" if info.get("reason") else ""))
        if info.get("output_tail"):
            print("    " + "\n    ".join(info["output_tail"].splitlines()[-8:]))
        if res.ok and info["status"] != "passed":
            rc = 1
    if args.json:
        print(json.dumps(res.record, indent=2, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
