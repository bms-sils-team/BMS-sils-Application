"""bms_core: requirement model, scenario generation, oracle, evidence and report
for the BMS SILS platform.

Rule: nothing in bms_core.oracle may import DUT configuration. The oracle judges
only from the requirement set and the logged signals (see PROJECT_DIRECTION.md).
"""

__version__ = "0.1.0"
