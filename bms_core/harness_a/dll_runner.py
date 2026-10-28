"""ctypes binding for the DUT DLLs built by tools/build_dut_dll.ps1.

Two DUT interfaces are supported and detected from the DLL's exports:

* **v2** (``bms_dut_step_v2``, dut/interface/bms_dut_v2.h): 4 inputs (max/min group
  voltage, pack current, temperature), 6 channels (COV CUV OCC OCD OT UT), flat
  thresholds[12]/delays[12]/count[6]/tripped[6] arrays. This is the platform contract.
* **v1** (dut/Core/Inc/bms_protection.h, the unchanged PoC example): 3 inputs, 4
  channels. ``entry="caller"`` (default) drives ``bms_protection_caller_step`` (the flat
  entry the Simulink C Caller uses, so the wrapper's slot mapping is under test);
  ``entry="step"`` drives ``bms_protection_step`` with the structs directly.

The harness owns the state (caller-owned by contract) and feeds state_out of tick k
into state_in of tick k+1, exactly like the Simulink Unit Delay loop.
"""

from __future__ import annotations

import ctypes as C
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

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
class DutDll:
    """Thin wrapper around the exported C functions (v2 preferred, v1 fallback)."""

    def __init__(self, path: Optional[Path] = None, entry: str = "caller"):
        self.path = Path(path or DEFAULT_DLL)
        if not self.path.exists():
            raise FileNotFoundError(f"DUT DLL not built: {self.path} (run tools/build_dut_dll.ps1)")
        self._lib = C.CDLL(str(self.path))
        try:
            self._v2 = self._lib.bms_dut_step_v2
        except AttributeError:
            self._v2 = None
        if self._v2 is not None:
            self.interface, self.entry = "v2", "v2"
            self.channels, self.signals = CHANNELS_V2, SIGNALS_V2
            self._v2.restype = C.c_int
            self._v2.argtypes = [C.c_float, C.c_float, C.c_float, C.c_float,
                                 C.POINTER(C.c_float), C.POINTER(C.c_uint32),
                                 C.POINTER(C.c_uint32), C.POINTER(C.c_int32),
                                 C.POINTER(C.c_uint32), C.POINTER(C.c_int32),
                                 C.POINTER(C.c_int32), C.POINTER(C.c_int32), C.POINTER(C.c_uint32)]
            return
        if entry not in ("caller", "step"):
            raise ValueError(f"entry must be 'caller' or 'step', got {entry!r}")
        self.interface, self.entry = "v1", entry
        self.channels, self.signals = CHANNELS_V1, SIGNALS_V1
        self._caller = self._lib.bms_protection_caller_step
        self._caller.restype = C.c_int
        self._caller.argtypes = [C.c_float, C.c_float, C.c_float,
                                 C.POINTER(C.c_float), C.POINTER(C.c_uint32),
                                 C.POINTER(C.c_uint32), C.POINTER(C.c_int32),
                                 C.POINTER(C.c_uint32), C.POINTER(C.c_int32),
                                 C.POINTER(C.c_int32), C.POINTER(C.c_int32), C.POINTER(C.c_uint32)]
        self._step = self._lib.bms_protection_step
        self._step.restype = C.c_int
        self._step.argtypes = [C.POINTER(_Inputs), C.POINTER(_Config), C.POINTER(_State), C.POINTER(_State), C.POINTER(_Outputs)]
        self._reset = self._lib.bms_protection_reset
        self._reset.restype = None
        self._reset.argtypes = [C.POINTER(_State)]

    def reset_state(self):
        if self.interface == "v2":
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


def run_sequence(dll: DutDll, config: DutConfig, inputs: np.ndarray, *, ts_s: float = 0.1,
                 initial_state=None) -> dict:
    """Run a tick sequence through the DUT and return a signal log dict.

    ``inputs`` is an (N, 3) or (N, 4) float array of [max_group_voltage_v, min_group_voltage_v,
    pack_current_a[, temperature_c]] per tick (NaN allowed to inject invalid samples). A v2 DUT
    given 3 columns sees the nominal temperature; a v1 DUT given 4 columns ignores the 4th and
    the log then carries only the signals the DUT actually saw. Returns columns compatible with
    bms_core.oracle.SignalLog.from_csv plus per-channel counters.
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
    for k in range(n):
        r, state = dll.step(tuple(inputs[k]), cfg, state)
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
