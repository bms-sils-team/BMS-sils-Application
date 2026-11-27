"""The firmware of a Python closed-loop run: the entries of a v2 DUT DLL called once per tick as the harness calls them.

The DLL is checked and loaded by ``bms_core.harness_a.dll_runner.DutDll`` (its build record, the x64 machine, the v2
entry). The entries are then bound by name, and only the ones the job names are called, in the order of the C Callers
of the harness (bms_engine.build_harness):

1. the command entry (``job.dut.command_entry``) with the sixteen command values of the tick;
2. the step entry with the four inputs, the thresholds and delays of the job, and the counts and trip states of the
   tick before (the unit delays of the harness, zeros at the start);
3. the telemetry entry and the report entry (``telemetry_entry``, ``report_entry``).

The reset entry (``reset_entry``) is called once, before the first tick. As the output ports of a C Caller, the output
buffers keep their values from one tick to the next (zeros before the first call); nothing is cleared before a call.

A DUT whose simulation part has a bus between a host MCU and its IC exports the fault entry ``bms_dut_bus_lost_v2``
(dut/interface/bms_dut_v2_bus.h; the platform's virtual gauge defines it). The job does not name it: it is looked for
in the DLL (``has_bus``), and ``bus_lost`` takes the bus away or gives it back, before the entries of a tick.

A DLL built with coverage (bms_core.dut_build_clang, ``coverage=True``) exports the three entries of the LLVM profile
runtime (PROFILE_ENTRIES): ``coverage_start`` sets its counters to zero before the run, ``coverage_write`` writes the
profile of the run to a file. A DLL without them has no coverage (``instrumented`` False).
"""

from __future__ import annotations

import ctypes as C
from pathlib import Path
from typing import Optional

import numpy as np

from bms_core.harness_a.dll_runner import DutDll

N_CHANNELS = 6
N_COMMANDS = 16
N_TELEMETRY = 8
N_REPORT = 16
PROFILE_ENTRIES = ("__llvm_profile_set_filename", "__llvm_profile_reset_counters", "__llvm_profile_write_file")
BUS_ENTRY = "bms_dut_bus_lost_v2"       # the fault entry of a simulation part with a bus (bms_core.dut_build.FAULT_ENTRIES)


class FirmwareError(RuntimeError):
    """An entry the job names is missing from the DLL."""


class Firmware:
    def __init__(self, dll_path: Path, *, entry: str, thresholds, delays, reset_entry: Optional[str] = None,
                 telemetry_entry: Optional[str] = None, command_entry: Optional[str] = None,
                 report_entry: Optional[str] = None):
        self.dll = DutDll(Path(dll_path), interface="v2", require_record=True)
        self.lib = C.CDLL(str(self.dll.loaded_path))
        self.step_fn = self._bind(entry, C.c_int, [C.c_float, C.c_float, C.c_float, C.c_float,
                                                   C.POINTER(C.c_float), C.POINTER(C.c_uint32),
                                                   C.POINTER(C.c_uint32), C.POINTER(C.c_int32),
                                                   C.POINTER(C.c_uint32), C.POINTER(C.c_int32),
                                                   C.POINTER(C.c_int32), C.POINTER(C.c_int32), C.POINTER(C.c_uint32)])
        self.reset_fn = self._bind(reset_entry, None, []) if reset_entry else None
        self.telemetry_fn = self._bind(telemetry_entry, None, [C.POINTER(C.c_float)]) if telemetry_entry else None
        self.command_fn = self._bind(command_entry, None, [C.POINTER(C.c_float)]) if command_entry else None
        self.report_fn = self._bind(report_entry, None, [C.POINTER(C.c_float)]) if report_entry else None
        self.bus_fn = self._find(BUS_ENTRY, None, [C.c_int32])
        thr = [float(np.float32(x)) for x in thresholds]
        dly = [int(x) for x in delays]
        if len(thr) != 12 or len(dly) != 12:
            raise FirmwareError("a v2 DUT needs 12 thresholds and 12 delays")
        self.thresholds = (C.c_float * 12)(*thr)
        self.delays = (C.c_uint32 * 12)(*dly)
        self.count_in = (C.c_uint32 * N_CHANNELS)()
        self.tripped_in = (C.c_int32 * N_CHANNELS)()
        self.count_out = (C.c_uint32 * N_CHANNELS)()
        self.tripped_out = (C.c_int32 * N_CHANNELS)()
        self.ce, self.de, self.mask = C.c_int32(), C.c_int32(), C.c_uint32()
        self._refs = (C.byref(self.ce), C.byref(self.de), C.byref(self.mask))
        self.command_buffer = (C.c_float * N_COMMANDS)()
        self.telemetry_buffer = (C.c_float * N_TELEMETRY)()
        self.report_buffer = (C.c_float * N_REPORT)()
        self.status = 0
        self.profile = self._profile_entries()
        self._profile_name = None                # the runtime keeps the pointer to the file name: kept alive here

    def _profile_entries(self):
        """The three entries of the LLVM profile runtime of a DLL built with coverage, or None."""
        try:
            set_name, reset, write = (getattr(self.lib, n) for n in PROFILE_ENTRIES)
        except AttributeError:
            return None
        set_name.argtypes, set_name.restype = [C.c_char_p], None
        reset.argtypes, reset.restype = [], None
        write.argtypes, write.restype = [], C.c_int
        return set_name, reset, write

    @property
    def instrumented(self) -> bool:
        return self.profile is not None

    def coverage_start(self) -> None:
        """The counters to zero, so that the profile counts the calls of this run only (one loaded DLL may serve several
        runs of a process)."""
        if self.profile is not None:
            self.profile[1]()

    def coverage_write(self, path: Path) -> bool:
        """Write the profile of the run to ``path`` (an old file there is removed first, so it holds one profile)."""
        if self.profile is None:
            return False
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            path.unlink()
        self._profile_name = C.create_string_buffer(str(path).encode("mbcs"))
        self.profile[0](self._profile_name)
        return self.profile[2]() == 0 and path.is_file()

    def _find(self, name: str, restype, argtypes):
        """An entry the job does not name and the DLL may have: the function, or None when the DLL does not export it."""
        try:
            fn = getattr(self.lib, str(name))
        except AttributeError:
            return None
        fn.restype = restype
        fn.argtypes = argtypes
        return fn

    @property
    def has_bus(self) -> bool:
        """Whether the DUT has a bus between a host MCU and its IC that the platform can take away."""
        return self.bus_fn is not None

    def bus_lost(self, lost: bool) -> None:
        """Take the bus between the host MCU and its IC away (True) or give it back (False). A level: it holds until
        the next call. Nothing for a DUT without the entry."""
        if self.bus_fn is not None:
            self.bus_fn(1 if lost else 0)

    def _bind(self, name: str, restype, argtypes):
        try:
            fn = getattr(self.lib, str(name))
        except AttributeError:
            raise FirmwareError(f"{self.dll.path.name} does not provide {name}") from None
        fn.restype = restype
        fn.argtypes = argtypes
        return fn

    @property
    def sha256(self) -> str:
        return self.dll.sha256

    def reset(self) -> None:
        if self.reset_fn is not None:
            self.reset_fn()

    def tick(self, vmax: float, vmin: float, current: float, temperature: float, commands=None) -> None:
        """One tick: command (when named), step, telemetry and report (when named). The inputs are the float32
        values of the tick."""
        if self.command_fn is not None:
            for i, v in enumerate(commands):
                self.command_buffer[i] = v
            self.command_fn(self.command_buffer)
        C.memmove(self.count_in, self.count_out, C.sizeof(self.count_in))
        C.memmove(self.tripped_in, self.tripped_out, C.sizeof(self.tripped_in))
        self.status = int(self.step_fn(vmax, vmin, current, temperature, self.thresholds, self.delays, self.count_in,
                                       self.tripped_in, self.count_out, self.tripped_out, *self._refs))
        if self.telemetry_fn is not None:
            self.telemetry_fn(self.telemetry_buffer)
        if self.report_fn is not None:
            self.report_fn(self.report_buffer)
