"""Tier A harness: drive the unmodified DUT DLL tick by tick from Python.

Exact float32 control, microsecond runs, used for boundary/timing/fault scenarios
and for the oracle self-tests. The ctypes layouts mirror dut/Core/Inc/bms_protection.h.
"""

from .dll_runner import DutDll, DutConfig, ChannelConfig, TickResult, run_sequence  # noqa: F401
