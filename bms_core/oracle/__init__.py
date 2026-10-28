"""Requirement-driven oracle: pure functions over (requirement, signal log).

Independence rule: this package must never import DUT configuration, read
dut_params.json, or accept DUT thresholds/delays as inputs. A test under
tests/python enforces the import ban.
"""

from .checks import (  # noqa: F401
    PASS,
    FAIL,
    INCONCLUSIVE,
    CheckResult,
    SignalLog,
    evaluate_trip_requirement,
    aggregate,
)
