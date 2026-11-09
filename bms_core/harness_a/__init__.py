"""Tier A harness: drive the unmodified DUT DLL tick by tick from Python.

Exact float32 control, microsecond runs, used for boundary/timing/fault scenarios
and for the oracle self-tests. The ctypes layouts mirror dut/Core/Inc/bms_protection.h.
The judging commands run the DUT in a worker process (bms_core.harness_a.worker.IsolatedDut).
"""

from .dll_runner import (DutDll, DutConfig, DutLoadError, DutRuntimeError, ChannelConfig, TickResult,  # noqa: F401
                         run_sequence)
