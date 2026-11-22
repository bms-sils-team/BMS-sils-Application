"""The Python closed-loop engine: a Tier B run without MATLAB.

The plant (series groups of parallel M50T cells, the group reference of the MATLAB tests), the sensor-fault injector
and the firmware DLL, tick by tick, writing the files of ``bms_engine.run_job`` so that the judge, the app and the report
read them unchanged. It runs only when it is asked for (``adapter="python"``); the MATLAB engine stays the default.
Modules: cells (the stage tables), pack (the group solver), thermal (the heat model of pack.thermal), grid (tick grid,
held profiles), faults (the injector), stepper (the firmware entries), csvout (the CSV format), loop (one job), adapter
(the DUT build and the child process).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

KERNEL_NAME = "bms_pyengine"
KERNEL_VERSION = "0.1.0"
PACKAGE_DIR = Path(__file__).resolve().parent


def kernel_sources_sha256() -> str:
    """One SHA-256 over the source files of this package (sorted by name): the identity of the engine of a run."""
    h = hashlib.sha256()
    for p in sorted(PACKAGE_DIR.glob("*.py")):
        h.update(p.name.encode("utf-8") + b"\0" + p.read_bytes())
    return h.hexdigest()
