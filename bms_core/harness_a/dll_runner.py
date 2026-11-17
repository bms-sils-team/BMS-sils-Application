"""ctypes binding for the DUT DLLs built by bms_core.dut_build (and tools/build_dut_dll.ps1).

Two DUT interfaces are supported:

* **v2** (``bms_dut_step_v2``, dut/interface/bms_dut_v2.h): 4 inputs (max/min group
  voltage, pack current, temperature), 6 channels (COV CUV OCC OCD OT UT), flat
  thresholds[12]/delays[12]/count[6]/tripped[6] arrays. This is the platform contract.
* **v1** (dut/Core/Inc/bms_protection.h, the unchanged PoC example): 3 inputs, 4
  channels. ``entry="caller"`` (default) drives ``bms_protection_caller_step`` (the flat
  entry the Simulink C Caller uses, so the wrapper's slot mapping is under test);
  ``entry="step"`` drives ``bms_protection_step`` with the structs directly.

The harness owns the state (caller-owned by contract) and feeds state_out of tick k
into state_in of tick k+1, exactly like the Simulink Unit Delay loop.

Loading rules (gap G2; a DUT build or interface problem is never a logic verdict):

* Every problem that makes the DLL unusable raises :class:`DutLoadError` with a verdict
  reason code: DUT_BUILD_FAILED (DLL missing, empty, not an x64 DLL, not loadable, or
  the last build in its folder failed), DUT_INTERFACE (the expected entry is not
  exported, or the last build failed its interface check), DUT_RECORD_MISMATCH (the
  build record next to the DLL describes other bytes or is unreadable, or is missing
  while ``require_record=True``). Callers report every scenario INCONCLUSIVE with that
  code; loading never raises OSError or AttributeError.
* The expected interface is ``interface=`` when given, else the entry named by the
  build record next to the DLL, else v2 for a file named ``bms_dut_v2.dll``. When v2 is
  expected and ``bms_dut_step_v2`` is not exported, loading fails (DUT_INTERFACE): there
  is no silent fallback to the v1 entry. Only a DLL with no expectation (no record,
  another name, e.g. the mutant DLLs) is auto-detected (v2 preferred, then v1).
* A build record next to the DLL is always checked: its status must be ok, its DLL
  SHA-256 must equal the bytes that are loaded, and the sources and headers it records
  must be unchanged since the build. A record of the build contract that names another
  DLL (the last build of that folder made another file) refuses this one. A record written
  by the build script before 2026-11-06 (no status) is accepted only when its artifact hash
  matches and ``require_record`` is False. ``require_record=True`` also refuses a DLL
  without a record.
* The bytes that are loaded are a copy in the temp folder named by their SHA-256
  (``shadow_copy``, default on). So this process never locks the DLL in the build folder
  (a rebuild can delete it), and a rebuilt DLL at the same path is really loaded instead
  of the module Windows already holds for that path.
* A DUT runs in the process that loads it. The judging commands load it in a worker
  process instead (bms_core/harness_a/worker.py), so a DUT that ends the process or never
  returns cannot end or block them; a call that does not complete there raises
  :class:`DutRuntimeError`.
"""

from __future__ import annotations

import ctypes as C
import hashlib
import os
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from bms_core.dut_build import COMMAND_DEFAULTS as _COMMAND_DEFAULTS
from bms_core.dut_build import (COMMAND_NAMES, DUT_BUILD_FAILED, DUT_INTERFACE, DUT_RECORD_MISMATCH, PE_MACHINE_X64,
                                PE_MACHINES, REPORT_NAMES, check_build_record, legacy_record_sha256, pe_info,
                                read_build_record, record_names_dll)

CHANNELS_V1 = ("COV", "CUV", "OCC", "OCD")
CHANNELS_V2 = ("COV", "CUV", "OCC", "OCD", "OT", "UT")
CHANNELS = CHANNELS_V1          # backwards-compatible alias (v1 layout)
SIGNALS_V1 = ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a")
SIGNALS_V2 = SIGNALS_V1 + ("temperature_c",)
NOMINAL_TEMPERATURE_C = 25.0

_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DLL = _ROOT / "build" / "dut" / "bms_protection.dll"
DEFAULT_DLL_V2 = _ROOT / "build" / "dut_v2" / "bms_dut_v2.dll"
DEFAULT_DLL_V1_AS_V2 = _ROOT / "build" / "dut_v1_as_v2" / "bms_dut_v2.dll"

ENTRY_V2 = "bms_dut_step_v2"
RESET_ENTRY_V2 = "bms_dut_reset_v2"     # optional, see bms_core.dut_build.RESET_ENTRY
TELEMETRY_ENTRY_V2 = "bms_dut_telemetry_v2"     # optional, see bms_core.dut_build.TELEMETRY_ENTRY
#: log columns of the eight telemetry values, in the order of the entry (dut/interface/bms_dut_v2_telemetry.h)
TELEMETRY_COLUMNS = ("fw_max_group_voltage_v", "fw_min_group_voltage_v", "fw_pack_current_a", "fw_temperature_c",
                     "fw_soc_pct", "fw_status", "fw_supply_hold", "fw_spare")
TELEMETRY_NONE_BELOW = -1.0e29          # BMS_DUT_V2_TLM_NONE is -1.0e30f: a value the firmware does not have
COMMAND_ENTRY_V2 = "bms_dut_command_v2"         # optional, see bms_core.dut_build.COMMAND_ENTRY
REPORT_ENTRY_V2 = "bms_dut_report_v2"           # optional, see bms_core.dut_build.REPORT_ENTRY
#: the sixteen command values (dut/interface/bms_dut_v2_command.h; names in bms_core.dut_build.COMMAND_NAMES) and what
#: a scenario that sets none gives the DUT (NaN: the slot has no value)
COMMAND_DEFAULTS = tuple(float("nan") if v is None else float(v) for v in _COMMAND_DEFAULTS)
COMMAND_COLUMNS = tuple("cmd_" + name for name in COMMAND_NAMES)
#: {command: the value it has before a run and where a scenario sets none} (None: the slot has no value)
COMMAND_DEFAULT_OF = dict(zip(COMMAND_NAMES, _COMMAND_DEFAULTS))
#: log columns of the sixteen report values, in the order of the entry (dut/interface/bms_dut_v2_report.h)
REPORT_COLUMNS = tuple("rpt_" + name for name in REPORT_NAMES)
VALUE_NONE = -1.0e30                    # BMS_DUT_V2_CMD_NONE / BMS_DUT_V2_RPT_NONE: a slot without a value
ENTRY_V1_CALLER = "bms_protection_caller_step"
SHADOW_DIR = Path(tempfile.gettempdir()) / "bms_sils_dut_cache"
SHADOW_KEEP_DAYS = 14


class DutLoadError(RuntimeError):
    """The DUT DLL cannot be used. Always a DUT build or interface problem, never a logic verdict:
    callers report every affected scenario INCONCLUSIVE with ``reason_code``.

    ``reason_code``: DUT_BUILD_FAILED | DUT_INTERFACE | DUT_RECORD_MISMATCH; ``reason``: one English
    line for reports; ``path``: the DLL that was asked for.
    """

    def __init__(self, reason_code: str, reason: str, path=None):
        super().__init__(f"{reason_code}: {reason}")
        self.reason_code = reason_code
        self.reason = reason
        self.path = Path(path) if path is not None else None


class DutRuntimeError(RuntimeError):
    """A call into a loaded DUT did not complete normally. Never a logic verdict: the scenario it was running is
    INCONCLUSIVE with ``reason_code``.

    ``reason_code``: DUT_INTERFACE when the call raised (ctypes turns an exception inside the DUT, such as an access
    violation, into OSError: a crash inside the DUT, or an entry signature that does not match the contract);
    DUT_RUNTIME when the DUT ended the worker process running it (exit, abort, a fatal crash) or did not return within
    the time limit (bms_core/harness_a/worker.py); DUT_RECORD_MISMATCH when a restarted worker found other bytes at the
    DLL path. ``reason``: one English line; ``detail``: a small dict for the evidence.
    """

    def __init__(self, reason_code: str, reason: str, detail: Optional[dict] = None):
        super().__init__(f"{reason_code}: {reason}")
        self.reason_code = reason_code
        self.reason = reason
        self.detail = dict(detail or {})


# ------------------------------------------------------------------ v1 struct layouts
class _ChannelConfig(C.Structure):
    _fields_ = [("trip_threshold", C.c_float), ("recovery_threshold", C.c_float),
                ("trip_delay_ticks", C.c_uint32), ("recovery_delay_ticks", C.c_uint32)]


class _Config(C.Structure):
    _fields_ = [("cov", _ChannelConfig), ("cuv", _ChannelConfig), ("occ", _ChannelConfig), ("ocd", _ChannelConfig)]


class _Inputs(C.Structure):
    _fields_ = [("max_group_voltage_v", C.c_float), ("min_group_voltage_v", C.c_float), ("pack_current_a", C.c_float)]


class _ChannelState(C.Structure):
    _fields_ = [("count", C.c_uint32), ("tripped", C.c_int32)]


class _State(C.Structure):
    _fields_ = [("cov", _ChannelState), ("cuv", _ChannelState), ("occ", _ChannelState), ("ocd", _ChannelState)]


class _Outputs(C.Structure):
    _fields_ = [("cov_trip", C.c_int32), ("cuv_trip", C.c_int32), ("occ_trip", C.c_int32), ("ocd_trip", C.c_int32),
                ("charge_enable", C.c_int32), ("discharge_enable", C.c_int32), ("fault_mask", C.c_uint32)]


@dataclass
class StateV2:
    """Caller-owned v2 state: count/tripped per channel in slot order."""
    count: list = field(default_factory=lambda: [0] * 6)
    tripped: list = field(default_factory=lambda: [0] * 6)


# ------------------------------------------------------------------ configuration
@dataclass
class ChannelConfig:
    trip: float
    recovery: float
    trip_delay_ticks: int
    recovery_delay_ticks: int


@dataclass
class DutConfig:
    """DUT configuration. This is DUT data (dut_params), never an oracle input."""
    cov: ChannelConfig
    cuv: ChannelConfig
    occ: ChannelConfig
    ocd: ChannelConfig
    ot: Optional[ChannelConfig] = None
    ut: Optional[ChannelConfig] = None

    @property
    def channels(self) -> tuple:
        return CHANNELS_V2 if (self.ot is not None and self.ut is not None) else CHANNELS_V1

    def as_struct(self) -> _Config:
        s = _Config()
        for ch in ("cov", "cuv", "occ", "ocd"):
            c = getattr(self, ch)
            setattr(s, ch, _ChannelConfig(np.float32(c.trip), np.float32(c.recovery),
                                          int(c.trip_delay_ticks), int(c.recovery_delay_ticks)))
        return s

    def as_flat(self) -> tuple[list[float], list[int]]:
        """thresholds / delays in slot order (cov, cuv, occ, ocd[, ot, ut]) x (trip, recovery): 8 or 12 values."""
        t: list[float] = []
        d: list[int] = []
        for ch in [c.lower() for c in self.channels]:
            c = getattr(self, ch)
            t += [float(c.trip), float(c.recovery)]
            d += [int(c.trip_delay_ticks), int(c.recovery_delay_ticks)]
        return t, d

    @classmethod
    def from_flat(cls, thresholds: Iterable[float], delays: Iterable[int]) -> "DutConfig":
        t, d = list(thresholds), list(delays)
        if len(t) not in (8, 12) or len(d) != len(t):
            raise ValueError(f"thresholds/delays must both have 8 (v1) or 12 (v2) entries, got {len(t)}/{len(d)}")
        mk = lambda i: ChannelConfig(t[2 * i], t[2 * i + 1], d[2 * i], d[2 * i + 1])
        extra = {"ot": mk(4), "ut": mk(5)} if len(t) == 12 else {}
        return cls(mk(0), mk(1), mk(2), mk(3), **extra)


@dataclass
class TickResult:
    status: int
    tripped: dict            # channel -> 0/1
    count: dict              # channel -> uint32
    charge_enable: int
    discharge_enable: int
    fault_mask: int


# ------------------------------------------------------------------ DLL wrapper
V1_EXPORTS = ("bms_protection_caller_step", "bms_protection_step", "bms_protection_reset")


def _expected_from_record(rec: Optional[dict]) -> Optional[str]:
    """'v2' / 'v1' when a build record names the entry (new records: 'entry'; older ones: 'interface')."""
    if not rec:
        return None
    entry = str(rec.get("entry") or "")
    iface = rec.get("interface")
    iface = str(iface.get("header") or "") if isinstance(iface, dict) else str(iface or "")
    if entry == ENTRY_V2 or (not entry and iface.startswith(ENTRY_V2)):
        return "v2"
    if entry == ENTRY_V1_CALLER or (not entry and iface.startswith(ENTRY_V1_CALLER)):
        return "v1"
    return None


def _prune_shadow_dir() -> None:
    """Delete shadow copies not touched for SHADOW_KEEP_DAYS (a copy still loaded somewhere cannot be deleted)."""
    try:
        limit = time.time() - SHADOW_KEEP_DAYS * 86400
        for p in SHADOW_DIR.glob("*.dll"):
            try:
                if p.stat().st_mtime < limit:
                    p.unlink()
            except OSError:
                pass
    except OSError:
        pass


def _shadow_copy(path: Path, data: bytes, sha: str) -> Optional[Path]:
    """A copy of the DLL bytes named by their SHA-256 in SHADOW_DIR (reused when present), or None if it cannot be made."""
    try:
        SHADOW_DIR.mkdir(parents=True, exist_ok=True)
        target = SHADOW_DIR / f"{path.stem}__{sha[:16]}{path.suffix or '.dll'}"
        try:
            if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == sha:
                os.utime(target)
                return target
        except OSError:
            pass
        tmp = SHADOW_DIR / f".{target.name}.{os.getpid()}.tmp"
        tmp.write_bytes(data)
        try:
            os.replace(tmp, target)
        except OSError:
            # another process holds a copy with this name: it is usable if its bytes are the same
            try:
                tmp.unlink()
            except OSError:
                pass
            if not (target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == sha):
                return None
        _prune_shadow_dir()
        return target
    except OSError:
        return None


class DutDll:
    """Thin wrapper around the exported C functions of a v2 or v1 DUT DLL (loading rules: module docstring).

    ``interface``: "v2" / "v1" to require that interface, None to use the build record, the file name or
    auto-detection. ``require_record``: refuse a DLL without a matching build record. ``shadow_copy``: load a
    copy named by the SHA-256 (default) instead of the file itself. Raises :class:`DutLoadError`.

    After loading: ``sha256`` (of the loaded bytes), ``loaded_path``, ``exports``, ``build_record`` (the
    checked record or None) and ``record_status`` ("ok", "legacy" for an older record whose hash matches,
    "missing").
    """

    def __init__(self, path: Optional[Path] = None, entry: str = "caller", *, interface: Optional[str] = None,
                 require_record: bool = False, shadow_copy: bool = True):
        self.path = Path(path or DEFAULT_DLL)
        if interface not in (None, "v1", "v2"):
            raise ValueError(f"interface must be 'v1', 'v2' or None, got {interface!r}")
        data = self._read(self.path)
        self.sha256 = hashlib.sha256(data).hexdigest()
        self.build_record, self.record_status = self._check_record(require_record)
        try:
            machine, exports = pe_info(data)
        except ValueError as e:
            raise DutLoadError(DUT_BUILD_FAILED, f"{self.path.name} is not a Windows DLL ({e})", self.path) from None
        if machine != PE_MACHINE_X64:
            raise DutLoadError(DUT_BUILD_FAILED, f"{self.path.name} is built for {PE_MACHINES.get(machine, hex(machine))}; "
                               f"the Tier A harness (64-bit Python) needs an x64 DLL", self.path)
        self.exports = list(exports)
        expected = interface or _expected_from_record(self.build_record) or ("v2" if self.path.stem.lower() == "bms_dut_v2" else None)
        has_v2 = ENTRY_V2 in self.exports
        has_v1 = all(e in self.exports for e in V1_EXPORTS)
        if expected == "v2" and not has_v2:
            raise DutLoadError(DUT_INTERFACE, f"{self.path.name} does not export {ENTRY_V2}, the v2 entry the DUT must provide "
                               f"(exports: {', '.join(self.exports) or 'none'})", self.path)
        if expected == "v1" and not has_v1:
            raise DutLoadError(DUT_INTERFACE, f"{self.path.name} does not export the v1 entries {', '.join(V1_EXPORTS)} "
                               f"(exports: {', '.join(self.exports) or 'none'})", self.path)
        if expected is None and not (has_v2 or has_v1):
            raise DutLoadError(DUT_INTERFACE, f"{self.path.name} exports neither {ENTRY_V2} (v2) nor the v1 entries "
                               f"{', '.join(V1_EXPORTS)} (exports: {', '.join(self.exports) or 'none'})", self.path)
        use_v2 = expected == "v2" or (expected is None and has_v2)
        if not use_v2 and entry not in ("caller", "step"):
            raise ValueError(f"entry must be 'caller' or 'step', got {entry!r}")
        self._lib, self.loaded_path = self._load(data, shadow_copy)
        if use_v2:
            self.interface, self.entry = "v2", "v2"
            self.channels, self.signals = CHANNELS_V2, SIGNALS_V2
            self._v2 = self._function(ENTRY_V2)
            self._v2.restype = C.c_int
            self._v2.argtypes = [C.c_float, C.c_float, C.c_float, C.c_float,
                                 C.POINTER(C.c_float), C.POINTER(C.c_uint32),
                                 C.POINTER(C.c_uint32), C.POINTER(C.c_int32),
                                 C.POINTER(C.c_uint32), C.POINTER(C.c_int32),
                                 C.POINTER(C.c_int32), C.POINTER(C.c_int32), C.POINTER(C.c_uint32)]
            # optional: firmware with internal state exports a reset entry (dut/interface/bms_dut_v2_reset.h)
            self._reset_v2 = None
            if RESET_ENTRY_V2 in self.exports:
                self._reset_v2 = self._function(RESET_ENTRY_V2)
                self._reset_v2.restype = None
                self._reset_v2.argtypes = []
            self._telemetry_v2 = None
            if TELEMETRY_ENTRY_V2 in self.exports:
                self._telemetry_v2 = self._function(TELEMETRY_ENTRY_V2)
                self._telemetry_v2.restype = None
                self._telemetry_v2.argtypes = [C.POINTER(C.c_float)]
            self._command_v2 = self._report_v2 = None
            if COMMAND_ENTRY_V2 in self.exports:
                self._command_v2 = self._function(COMMAND_ENTRY_V2)
                self._command_v2.restype = None
                self._command_v2.argtypes = [C.POINTER(C.c_float)]
            if REPORT_ENTRY_V2 in self.exports:
                self._report_v2 = self._function(REPORT_ENTRY_V2)
                self._report_v2.restype = None
                self._report_v2.argtypes = [C.POINTER(C.c_float)]
            return
        self._v2 = None
        self._reset_v2 = None
        self._telemetry_v2 = None
        self._command_v2 = self._report_v2 = None
        self.interface, self.entry = "v1", entry
        self.channels, self.signals = CHANNELS_V1, SIGNALS_V1
        self._caller = self._function("bms_protection_caller_step")
        self._caller.restype = C.c_int
        self._caller.argtypes = [C.c_float, C.c_float, C.c_float,
                                 C.POINTER(C.c_float), C.POINTER(C.c_uint32),
                                 C.POINTER(C.c_uint32), C.POINTER(C.c_int32),
                                 C.POINTER(C.c_uint32), C.POINTER(C.c_int32),
                                 C.POINTER(C.c_int32), C.POINTER(C.c_int32), C.POINTER(C.c_uint32)]
        self._step = self._function("bms_protection_step")
        self._step.restype = C.c_int
        self._step.argtypes = [C.POINTER(_Inputs), C.POINTER(_Config), C.POINTER(_State), C.POINTER(_State), C.POINTER(_Outputs)]
        self._reset = self._function("bms_protection_reset")
        self._reset.restype = None
        self._reset.argtypes = [C.POINTER(_State)]

    # -- loading -----------------------------------------------------------------------------------------
    def _read(self, path: Path) -> bytes:
        if not path.is_file():
            why = "not built"
            try:
                rec = read_build_record(path)
                if rec and rec.get("status") and rec.get("status") != "ok":
                    why = f"the last build in its folder ended {rec.get('status')}: {rec.get('reason', '')}"
            except ValueError:
                pass
            raise DutLoadError(DUT_BUILD_FAILED, f"DUT DLL not found: {path} ({why}; build it with "
                               f"tools/build_dut_dll.ps1 or bms_core.dut_build)", path)
        try:
            data = path.read_bytes()
        except OSError as e:
            raise DutLoadError(DUT_BUILD_FAILED, f"DUT DLL not readable: {path} ({e.strerror or e})", path) from None
        if not data:
            raise DutLoadError(DUT_BUILD_FAILED, f"DUT DLL is empty (0 bytes): {path}; a failed link leaves such a file, "
                               f"rebuild the DUT", path)
        return data

    def _check_record(self, require_record: bool) -> tuple[Optional[dict], str]:
        try:
            rec = read_build_record(self.path)
        except ValueError as e:
            raise DutLoadError(DUT_RECORD_MISMATCH, str(e), self.path) from None
        if rec is not None and record_names_dll(rec, self.path) and "status" not in rec and not require_record:
            # record of the build script before 2026-11-06: usable only when its hash matches the loaded bytes
            want = legacy_record_sha256(rec, self.path)
            if want is not None and want.lower() == self.sha256:
                return rec, "legacy"
            raise DutLoadError(DUT_RECORD_MISMATCH, f"{self.path.name} (sha256 {self.sha256[:12]}...) is not the DLL its "
                               f"build record describes (sha256 {str(want)[:12]}...)", self.path)
        if rec is not None and "status" in rec and not record_names_dll(rec, self.path):
            # a record of the build contract about another DLL: the last build of this folder made another file, so
            # this one is left over from an earlier build (a failed build deletes it, unless it could not be deleted)
            ok, reason, code, _rec = check_build_record(self.path, self.sha256)
            raise DutLoadError(code or DUT_RECORD_MISMATCH, reason, self.path)
        if (rec is None or not record_names_dll(rec, self.path)) and not require_record:
            return None, "missing"      # no record, or an old-format record about another DLL of the folder
        ok, reason, code, rec = check_build_record(self.path, self.sha256)
        if ok:
            return rec, "ok"
        raise DutLoadError(code or DUT_RECORD_MISMATCH, reason, self.path)

    def _load(self, data: bytes, shadow_copy: bool):
        errors = []
        candidates = []
        if shadow_copy:
            shadow = _shadow_copy(self.path, data, self.sha256)
            if shadow is not None:
                candidates.append(shadow)
        candidates.append(self.path)
        for p in candidates:
            try:
                if p == self.path and hashlib.sha256(p.read_bytes()).hexdigest() != self.sha256:
                    raise DutLoadError(DUT_RECORD_MISMATCH, f"{self.path.name} changed on disk while it was being loaded", self.path)
                return C.CDLL(str(p)), p
            except OSError as e:
                errors.append(f"{p.name}: {e}")
        raise DutLoadError(DUT_BUILD_FAILED, f"{self.path.name} could not be loaded ({'; '.join(errors)})", self.path)

    def _function(self, name: str):
        try:
            return getattr(self._lib, name)
        except AttributeError:
            raise DutLoadError(DUT_INTERFACE, f"{self.path.name} does not provide {name}", self.path) from None

    @property
    def internal_state(self) -> Optional[dict]:
        """The "internal_state" block of the checked build record (the variables that keep state between calls and
        the reset entry), or None when there is no record or an older builder wrote it."""
        return (self.build_record or {}).get("internal_state")

    @property
    def has_telemetry(self) -> bool:
        """True when the DUT exports the optional telemetry entry."""
        return self._telemetry_v2 is not None

    def telemetry(self) -> Optional[list]:
        """What the firmware has after the last tick: the eight values of the optional telemetry entry, in the order
        of TELEMETRY_COLUMNS, with NaN for a value the firmware does not have. None when the DUT has no such entry."""
        if self._telemetry_v2 is None:
            return None
        n = len(TELEMETRY_COLUMNS)
        buf = (C.c_float * n)(*([float("nan")] * n))
        self._telemetry_v2(buf)
        return [float(v) if v > TELEMETRY_NONE_BELOW else float("nan") for v in buf]

    @property
    def has_command(self) -> bool:
        """True when the DUT exports the optional command entry."""
        return self._command_v2 is not None

    def command(self, values) -> None:
        """Hand the DUT the command values of the coming tick (sixteen, in the order of COMMAND_NAMES; NaN = the slot
        has no value). Does nothing for a DUT without the command entry."""
        if self._command_v2 is None:
            return
        n = len(COMMAND_NAMES)
        if len(values) != n:
            raise ValueError(f"a command needs {n} values, got {len(values)}")
        self._command_v2((C.c_float * n)(*[VALUE_NONE if v != v else float(v) for v in values]))

    @property
    def has_report(self) -> bool:
        """True when the DUT exports the optional report entry."""
        return self._report_v2 is not None

    def report(self) -> Optional[list]:
        """What the firmware sends out after the last tick: the sixteen values of the optional report entry, in the
        order of REPORT_COLUMNS, with NaN for a value the firmware does not have. None without such an entry."""
        if self._report_v2 is None:
            return None
        n = len(REPORT_COLUMNS)
        buf = (C.c_float * n)(*([float("nan")] * n))
        self._report_v2(buf)
        return [float(v) if v > TELEMETRY_NONE_BELOW else float("nan") for v in buf]

    def reset_state(self):
        """The state at the start of a run. A v2 DUT with internal state is put back to its start values first."""
        if self.interface == "v2":
            if self._reset_v2 is not None:
                self._reset_v2()
            return StateV2()
        s = _State()
        self._reset(C.byref(s))
        return s

    def prepare_config(self, config: DutConfig):
        """Entry-specific configuration object to pass to step() for every tick."""
        t, d = config.as_flat()
        if self.interface == "v2":
            if len(t) != 12:
                raise ValueError("a v2 DUT needs 12 thresholds/delays (COV CUV OCC OCD OT UT); the config has only 8")
            return ((C.c_float * 12)(*[float(np.float32(x)) for x in t]), (C.c_uint32 * 12)(*d))
        if self.entry == "step":
            return config.as_struct()
        return ((C.c_float * 8)(*[float(np.float32(x)) for x in t[:8]]), (C.c_uint32 * 8)(*d[:8]))

    def step(self, inputs, config, state_in) -> tuple[TickResult, object]:
        """One tick. ``inputs`` has len(self.signals) entries. Returns (TickResult, state_out)."""
        f = [float(np.float32(x)) for x in inputs]
        if self.interface == "v2":
            thr, dly = config
            count_in = (C.c_uint32 * 6)(*state_in.count)
            tripped_in = (C.c_int32 * 6)(*state_in.tripped)
            count_out, tripped_out = (C.c_uint32 * 6)(), (C.c_int32 * 6)()
            ce, de, fm = C.c_int32(), C.c_int32(), C.c_uint32()
            rc = self._v2(C.c_float(f[0]), C.c_float(f[1]), C.c_float(f[2]), C.c_float(f[3]), thr, dly,
                          count_in, tripped_in, count_out, tripped_out, C.byref(ce), C.byref(de), C.byref(fm))
            res = TickResult(status=int(rc),
                             tripped={ch: int(tripped_out[i]) for i, ch in enumerate(CHANNELS_V2)},
                             count={ch: int(count_out[i]) for i, ch in enumerate(CHANNELS_V2)},
                             charge_enable=int(ce.value), discharge_enable=int(de.value), fault_mask=int(fm.value))
            return res, StateV2(list(count_out), list(tripped_out))
        if self.entry == "step":
            inp = _Inputs(f[0], f[1], f[2])
            state_out, out = _State(), _Outputs()
            rc = self._step(C.byref(inp), C.byref(config), C.byref(state_in), C.byref(state_out), C.byref(out))
            return _unpack(int(rc), state_out, out), state_out
        thr, dly = config
        chans = (state_in.cov, state_in.cuv, state_in.occ, state_in.ocd)
        count_in = (C.c_uint32 * 4)(*[c.count for c in chans])
        tripped_in = (C.c_int32 * 4)(*[c.tripped for c in chans])
        count_out, tripped_out = (C.c_uint32 * 4)(), (C.c_int32 * 4)()
        ce, de, fm = C.c_int32(), C.c_int32(), C.c_uint32()
        rc = self._caller(C.c_float(f[0]), C.c_float(f[1]), C.c_float(f[2]), thr, dly, count_in, tripped_in,
                          count_out, tripped_out, C.byref(ce), C.byref(de), C.byref(fm))
        state_out = _State(*[_ChannelState(count_out[i], tripped_out[i]) for i in range(4)])
        out = _Outputs(tripped_out[0], tripped_out[1], tripped_out[2], tripped_out[3], ce.value, de.value, fm.value)
        return _unpack(int(rc), state_out, out), state_out


def _unpack(rc: int, st: _State, out: _Outputs) -> TickResult:
    return TickResult(
        status=rc,
        tripped={"COV": out.cov_trip, "CUV": out.cuv_trip, "OCC": out.occ_trip, "OCD": out.ocd_trip},
        count={"COV": st.cov.count, "CUV": st.cuv.count, "OCC": st.occ.count, "OCD": st.ocd.count},
        charge_enable=out.charge_enable, discharge_enable=out.discharge_enable, fault_mask=out.fault_mask,
    )


class TickStepper:
    """A v2 DUT stepped tick by tick with buffers that are allocated once, for runs of millions of ticks
    (bms_core/long_run.py). One call of ``step`` is one tick of the platform, the calls and their order as in
    run_sequence: the command values are given first (a DUT with the command entry), then the step runs with the
    protection state of the tick before, then telemetry and report are asked (a DUT with these entries). As there, the
    DUT finds zeros in its outputs and "no value" in every telemetry and report slot before it writes them, and the
    command values of the tick in a buffer that is filled again before every call.

    After a step the outputs of the tick are the attributes ``status``, ``charge_enable``, ``discharge_enable`` and
    ``fault_mask``. ``telemetry_values()`` and ``report_values()`` give what the firmware has and what it sent, with NaN
    for a missing value, or None for a DUT without that entry; ``raw_telemetry()`` and ``raw_report()`` give the same
    as the DUT wrote it. ``commands`` is the list of the sixteen command values the next steps give (NaN: the slot has
    no value); change it with ``set_commands``."""

    def __init__(self, dll: "DutDll", config: DutConfig, *, reset: bool = True):
        if dll.interface != "v2":
            raise ValueError("the tick stepper needs a DUT with the v2 interface")
        self._step = dll._v2
        self._command = dll._command_v2
        self._telemetry = dll._telemetry_v2
        self._report = dll._report_v2
        self._thresholds, self._delays = dll.prepare_config(config)
        if reset:
            dll.reset_state()                                # the reset entry of a DUT with internal state
        self._count_in, self._count_out = (C.c_uint32 * 6)(), (C.c_uint32 * 6)()
        self._tripped_in, self._tripped_out = (C.c_int32 * 6)(), (C.c_int32 * 6)()
        self._state_size = C.sizeof(self._count_in)
        self._ce, self._de, self._mask = C.c_int32(), C.c_int32(), C.c_uint32()
        self._refs = (C.byref(self._ce), C.byref(self._de), C.byref(self._mask))
        nan = float("nan")
        self._command_buffer, self._command_values = (C.c_float * len(COMMAND_NAMES))(), (C.c_float * len(COMMAND_NAMES))()
        self._telemetry_buffer = (C.c_float * len(TELEMETRY_COLUMNS))()
        self._telemetry_none = (C.c_float * len(TELEMETRY_COLUMNS))(*([nan] * len(TELEMETRY_COLUMNS)))
        self._report_buffer = (C.c_float * len(REPORT_COLUMNS))()
        self._report_none = (C.c_float * len(REPORT_COLUMNS))(*([nan] * len(REPORT_COLUMNS)))
        self._sizes = (C.sizeof(self._command_buffer), C.sizeof(self._telemetry_buffer), C.sizeof(self._report_buffer))
        self.has_command, self.has_telemetry, self.has_report = (self._command is not None, self._telemetry is not None,
                                                                 self._report is not None)
        self.commands: list = []
        self.set_commands(COMMAND_DEFAULTS)
        self.status, self.charge_enable, self.discharge_enable, self.fault_mask = 0, 1, 1, 0
        self.ticks = 0

    def set_commands(self, values) -> None:
        """The command values of the steps that follow: sixteen numbers in the order of COMMAND_NAMES, NaN for a slot
        without a value."""
        values = [float(v) for v in values]
        if len(values) != len(COMMAND_NAMES):
            raise ValueError(f"a command needs {len(COMMAND_NAMES)} values, got {len(values)}")
        for i, v in enumerate(values):
            self._command_values[i] = VALUE_NONE if v != v else v
        self.commands = values

    def step(self, max_group_voltage_v: float, min_group_voltage_v: float, pack_current_a: float, temperature_c: float) -> int:
        """One tick; returns the status of the step (0, or -1 for a fail-safe tick)."""
        command_size, telemetry_size, report_size = self._sizes
        if self._command is not None:
            C.memmove(self._command_buffer, self._command_values, command_size)
            self._command(self._command_buffer)
        C.memset(self._count_out, 0, self._state_size)
        C.memset(self._tripped_out, 0, self._state_size)
        self._ce.value = self._de.value = 0
        self._mask.value = 0
        status = self._step(max_group_voltage_v, min_group_voltage_v, pack_current_a, temperature_c, self._thresholds,
                            self._delays, self._count_in, self._tripped_in, self._count_out, self._tripped_out, *self._refs)
        if self._telemetry is not None:
            C.memmove(self._telemetry_buffer, self._telemetry_none, telemetry_size)
            self._telemetry(self._telemetry_buffer)
        if self._report is not None:
            C.memmove(self._report_buffer, self._report_none, report_size)
            self._report(self._report_buffer)
        self._count_in, self._count_out = self._count_out, self._count_in          # the state of this tick feeds the next
        self._tripped_in, self._tripped_out = self._tripped_out, self._tripped_in
        self.status, self.charge_enable, self.discharge_enable = int(status), self._ce.value, self._de.value
        self.fault_mask = self._mask.value
        self.ticks += 1
        return self.status

    def telemetry_values(self) -> Optional[list]:
        """What the firmware has after the last tick, as DutDll.telemetry gives it. None without the entry."""
        if self._telemetry is None:
            return None
        return [v if v > TELEMETRY_NONE_BELOW else float("nan") for v in self._telemetry_buffer]

    def report_values(self) -> Optional[list]:
        """What the firmware sent after the last tick, as DutDll.report gives it. None without the entry."""
        if self._report is None:
            return None
        return [v if v > TELEMETRY_NONE_BELOW else float("nan") for v in self._report_buffer]

    def raw_telemetry(self) -> Optional[tuple]:
        """The telemetry values of the last tick as the DUT wrote them: a value that is not above TELEMETRY_NONE_BELOW
        (NaN included) is a missing one. None without the entry. Cheaper than telemetry_values() in a long loop."""
        return tuple(self._telemetry_buffer) if self._telemetry is not None else None

    def raw_report(self) -> Optional[tuple]:
        """The report values of the last tick as the DUT wrote them (see raw_telemetry)."""
        return tuple(self._report_buffer) if self._report is not None else None

    def tripped(self) -> list:
        """The trip states of the last tick, in slot order (COV CUV OCC OCD OT UT)."""
        return [int(v) for v in self._tripped_in]

    def counts(self) -> list:
        """The delay counters of the last tick, in slot order."""
        return [int(v) for v in self._count_in]


def command_array(commands, n: int) -> np.ndarray:
    """The (n, 16) command values of a run: ``commands`` (None, or an (n, 16) array in the order of COMMAND_NAMES)
    with the defaults of a pack that runs on its own where it is None."""
    if commands is None:
        return np.tile(np.asarray(COMMAND_DEFAULTS, dtype=np.float64), (n, 1))
    arr = np.asarray(commands, dtype=np.float64)
    if arr.shape != (n, len(COMMAND_NAMES)):
        raise ValueError(f"commands must have the shape ({n}, {len(COMMAND_NAMES)}), got {arr.shape}")
    return arr


def commands_from_segments(segments) -> Optional[np.ndarray]:
    """The (N, 16) command values of a Tier A scenario, or None when no segment sets a command (the DUT then gets the
    defaults in every tick). ``segments``: the segments of a ScenarioSpec, each with ``ticks`` and ``commands`` (a
    dict from a name of COMMAND_NAMES to a number). A command a segment leaves out has its default in that segment.
    Raises ValueError on a name that is no command."""
    segments = list(segments)
    if not any(getattr(seg, "commands", None) for seg in segments):
        return None
    rows = []
    for seg in segments:
        row = list(COMMAND_DEFAULTS)
        for name, value in (getattr(seg, "commands", None) or {}).items():
            if name not in COMMAND_NAMES:
                raise ValueError(f"unknown command {name!r}; the commands are {', '.join(COMMAND_NAMES)}")
            row[COMMAND_NAMES.index(name)] = float(value)
        rows += [row] * int(seg.ticks)
    return np.asarray(rows, dtype=np.float64)


def command_onset(log: dict) -> Optional[tuple]:
    """The first tick of a run log in which a command differs from its default (COMMAND_DEFAULTS), with the names of
    the commands that differ anywhere in the run: (tick, names). None when the log has no command column (the DUT has
    no command entry, so it was given none) or every command stayed at its default. A slot without a default counts
    from the first tick in which it has a value."""
    first, names = None, []
    for column, default in zip(COMMAND_COLUMNS, COMMAND_DEFAULTS):
        if column not in log:
            continue
        values = np.asarray(log[column], dtype=np.float64)
        differs = ~np.isnan(values) if default != default else ~(values == default)
        if differs.any():
            k = int(np.argmax(differs))
            first = k if first is None else min(first, k)
            names.append(column[len("cmd_"):])
    return None if first is None else (first, names)


def given_commands(log: dict) -> Optional[dict]:
    """{command: its value in every tick} from the command columns of a run log (COMMAND_COLUMNS; the rows of
    commands.csv read the same way), in the order of COMMAND_NAMES. None when the log has no command column: the DUT
    has no command entry, so it was given none."""
    out = {column[len("cmd_"):]: np.asarray(log[column], dtype=np.float64) for column in COMMAND_COLUMNS if column in log}
    return out or None


def log_before(log: dict, tick: int) -> dict:
    """A run log cut to the ticks before ``tick``: every column, with the tick time as it was."""
    return {k: (np.asarray(v)[:tick] if np.ndim(v) else v) for k, v in log.items()}


def run_sequence(dll: DutDll, config: DutConfig, inputs: np.ndarray, *, ts_s: float = 0.1,
                 initial_state=None, commands=None) -> dict:
    """Run a tick sequence through the DUT and return a signal log dict.

    ``inputs`` is an (N, 3) or (N, 4) float array of [max_group_voltage_v, min_group_voltage_v,
    pack_current_a[, temperature_c]] per tick (NaN allowed to inject invalid samples). A v2 DUT
    given 3 columns sees the nominal temperature; a v1 DUT given 4 columns ignores the 4th and
    the log then carries only the signals the DUT actually saw. Returns columns compatible with
    bms_core.oracle.SignalLog.from_csv plus per-channel counters. A DUT with the optional telemetry entry is
    asked after every tick, and the log then also carries the columns TELEMETRY_COLUMNS (what the firmware has;
    run information that no check reads). A DUT with the optional command entry is given the command values of
    every tick before the step (``commands``: an (N, 16) array, or None for the defaults of a pack that runs on its
    own), logged as COMMAND_COLUMNS; a DUT with the optional report entry is asked after every tick, logged as
    REPORT_COLUMNS. A DUT without these entries ignores ``commands`` and gets no such column.
    """
    inputs = np.asarray(inputs, dtype=np.float64)
    assert inputs.ndim == 2 and inputs.shape[1] in (3, 4)
    need = len(dll.signals)
    if inputs.shape[1] < need:
        inputs = np.column_stack([inputs, np.full(inputs.shape[0], NOMINAL_TEMPERATURE_C)])
    elif inputs.shape[1] > need:
        inputs = inputs[:, :need]
    cfg = dll.prepare_config(config)
    state = initial_state if initial_state is not None else dll.reset_state()
    n = inputs.shape[0]
    cols = {k: np.zeros(n, dtype=np.int64) for k in ("status", "charge_enable", "discharge_enable", "fault_mask")}
    trip = {ch: np.zeros(n, dtype=np.int64) for ch in dll.channels}
    count = {ch: np.zeros(n, dtype=np.int64) for ch in dll.channels}
    telemetry = np.full((n, len(TELEMETRY_COLUMNS)), np.nan) if getattr(dll, "has_telemetry", False) else None
    given = command_array(commands, n) if getattr(dll, "has_command", False) else None
    report = np.full((n, len(REPORT_COLUMNS)), np.nan) if getattr(dll, "has_report", False) else None
    for k in range(n):
        if given is not None:
            dll.command(given[k])
        r, state = dll.step(tuple(inputs[k]), cfg, state)
        if telemetry is not None:
            telemetry[k] = dll.telemetry()
        if report is not None:
            report[k] = dll.report()
        cols["status"][k] = r.status
        cols["charge_enable"][k] = r.charge_enable
        cols["discharge_enable"][k] = r.discharge_enable
        cols["fault_mask"][k] = r.fault_mask
        for ch in dll.channels:
            trip[ch][k] = r.tripped[ch]
            count[ch][k] = r.count[ch]
    log = {"t": np.arange(n) * ts_s, "ts_s": ts_s}
    for j, sig in enumerate(dll.signals):
        log[sig] = inputs[:, j].astype(np.float32).astype(np.float64)
    log.update(cols)
    for ch in dll.channels:
        log[f"trip_{ch.lower()}"] = trip[ch]
        log[f"count_{ch.lower()}"] = count[ch]
    if telemetry is not None:
        for j, name in enumerate(TELEMETRY_COLUMNS):
            log[name] = telemetry[:, j]
    if given is not None:
        for j, name in enumerate(COMMAND_COLUMNS):
            log[name] = given[:, j]
    if report is not None:
        for j, name in enumerate(REPORT_COLUMNS):
            log[name] = report[:, j]
    return log


def to_signal_log(log: dict):
    """Convert a run_sequence() dict into an oracle SignalLog (no CSV round-trip)."""
    from bms_core.oracle.checks import SignalLog
    return SignalLog(
        t=log["t"], ts_s=log["ts_s"],
        signals={k: log[k] for k in SIGNALS_V2 if k in log},
        tripped={ch: log[f"trip_{ch.lower()}"] for ch in CHANNELS_V2 if f"trip_{ch.lower()}" in log},
        charge_enable=log["charge_enable"], discharge_enable=log["discharge_enable"],
        status=log["status"], fault_mask=log["fault_mask"],
    )
