"""Spike S6 part 2 / regression anchor.

Replays the four PoC closed-loop logs (exported by MATLAB, kept in tests/fixtures/spike_s6) through
the Python oracle using an INDEPENDENT requirement set written from the scenario
intent, and checks that the oracle reproduces the PoC's known results:

    COV trip 4.9 s (no recovery)      CUV trip 4.9 s, recovery 6.9 s
    OCC trip 1.9 s, recovery 2.9 s    OCD trip 1.9 s, recovery 2.9 s

The requirement values below are deliberately NOT read from meta_*.json (which holds
the DUT configuration); they are restated by hand from the scenario definitions.
A second test flips one requirement threshold to prove the oracle reacts.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bms_core.oracle import FAIL, PASS, SignalLog, aggregate, evaluate_trip_requirement

HERE = Path(__file__).resolve().parents[2]
RUNS = HERE / "tests" / "fixtures" / "spike_s6"
TS = 0.1


def _req(rid, ch, signal, op, thr, n_s, rec_op=None, rec_thr=None, m_s=None, fet=None, bit=None):
    r = {
        "id": rid,
        "channel": ch,
        "kind": "trip",
        "status": "assumed",
        "condition": {"signal": signal, "operator": op,
                      "threshold": {"value": thr, "unit": "V" if "voltage" in signal else "A",
                                    "source": {"doc": "scenario intent"}, "derivation": "used directly"}},
        "qualification": {"time_s": n_s, "basis": "assumed-illustrative"},
        "tolerance": {"latency_ticks": 0, "threshold_abs_tierA": 0.0, "threshold_abs_tierB": 0.0},
        "expected_outputs": {"while_tripped": {fet: 0, "fault_mask_bit": bit}},
        "applicability": {"tiers": ["A", "B"]},
        "rationale": "PoC replay",
    }
    if rec_op:
        r["recovery"] = {"condition": {"signal": signal, "operator": rec_op,
                                       "threshold": {"value": rec_thr, "unit": r["condition"]["threshold"]["unit"],
                                                     "source": {"doc": "scenario intent"}, "derivation": "used directly"}},
                         "time_s": m_s, "basis": "assumed-illustrative"}
    return r


# Independent restatement of the four PoC scenarios (Scenarios/scenario_*.m)
REQS = {
    "COV": _req("REQ-COV-TRIP-01", "COV", "max_group_voltage_v", ">=", 4.20, 5.0,
                "<=", 4.10, 2.0, fet="charge_enable", bit=0),
    "CUV": _req("REQ-CUV-TRIP-01", "CUV", "min_group_voltage_v", "<=", 3.45, 5.0,
                ">=", 3.50, 2.0, fet="discharge_enable", bit=1),
    "OCC": _req("REQ-OCC-TRIP-01", "OCC", "pack_current_a", ">=", 40.0, 2.0,
                "<=", 5.0, 1.0, fet="charge_enable", bit=2),
    "OCD": _req("REQ-OCD-TRIP-01", "OCD", "pack_current_a", "<=", -40.0, 2.0,
                ">=", -5.0, 1.0, fet="discharge_enable", bit=3),
}

EXPECTED = {  # from the PoC's own PASS output (seconds)
    "COV": (4.9, None),
    "CUV": (4.9, 6.9),
    "OCC": (1.9, 2.9),
    "OCD": (1.9, 2.9),
}

needs_logs = pytest.mark.skipif(not RUNS.exists(), reason="run the MATLAB S6 export first")


@needs_logs
@pytest.mark.parametrize("scn", list(REQS))
def test_oracle_reproduces_poc_verdicts(scn):
    log = SignalLog.from_csv(RUNS / f"signals_{scn}.csv", TS)
    checks = evaluate_trip_requirement(REQS[scn], log)
    by_id = {c.check_id: c for c in checks}

    trip = by_id["CHK-TRIP-LATENCY"]
    assert trip.verdict == PASS, trip
    assert trip.measured["trip_time_s"] == pytest.approx(EXPECTED[scn][0], abs=1e-9)

    exp_rec = EXPECTED[scn][1]
    if exp_rec is None:
        # COV stays latched in the PoC: plant voltage never falls to 4.10 V after cutoff
        assert by_id["CHK-RECOVERY-COND"].verdict == "INCONCLUSIVE"
        assert by_id["CHK-RECOVERY-COND"].reason_code == "CONDITION_NEVER_MET"
    else:
        rec = by_id["CHK-RECOVERY-LATENCY"]
        assert rec.verdict == PASS, rec
        assert rec.measured["recovery_time_s"] == pytest.approx(exp_rec, abs=1e-9)

    # the inhibited FET must be 0 for the whole latched interval, and the mask bit set
    fet_checks = [c for c in checks if c.check_id.startswith("CHK-FET-")]
    assert fet_checks and all(c.verdict == PASS for c in fet_checks), fet_checks
    assert by_id["CHK-FAULTMASK"].verdict == PASS


@needs_logs
def test_oracle_detects_requirement_mismatch():
    """If the requirement demands a *different* threshold than the DUT used, the oracle must not PASS.

    COV log: the plant sits above 4.20 V from t=0. A requirement at 4.30 V is never
    reached, so the DUT trip at 4.9 s is a FALSE TRIP against that requirement.
    """
    log = SignalLog.from_csv(RUNS / "signals_COV.csv", TS)
    req = json.loads(json.dumps(REQS["COV"]))
    req["condition"]["threshold"]["value"] = 4.30
    checks = evaluate_trip_requirement(req, log)
    assert aggregate(checks) == FAIL
    assert any(c.reason_code == "FALSE_TRIP" for c in checks)


@needs_logs
def test_oracle_detects_wrong_delay():
    """A requirement demanding a 6.0 s qualification must not PASS a DUT configured for 5.0 s.

    In the closed-loop CUV log the under-voltage condition holds for exactly 50 ticks
    before the discharge FET opens and the voltage rebounds, so against a 60-tick
    requirement the condition never qualifies and the DUT's trip at tick 49 is a
    FALSE_TRIP (not merely early). Either reason proves the mismatch is caught.
    """
    log = SignalLog.from_csv(RUNS / "signals_CUV.csv", TS)
    req = json.loads(json.dumps(REQS["CUV"]))
    req["qualification"]["time_s"] = 6.0
    checks = evaluate_trip_requirement(req, log)
    assert aggregate(checks) == FAIL
    assert any(c.reason_code in ("EARLY_TRIP", "FALSE_TRIP") for c in checks), checks


@needs_logs
@pytest.mark.parametrize("scn, rid", [("COV", "REQ-COV-TRIP-01-ILL"), ("CUV", "REQ-CUV-TRIP-01-ILL"),
                                      ("OCC", "REQ-OCC-TRIP-01-ILL"), ("OCD", "REQ-OCD-TRIP-01-ILL")])
def test_oracle_with_loaded_yaml_requirement_set(scn, rid):
    """Same replay, but the requirement comes from the shipped YAML through the loader."""
    from bms_core.requirements import load_requirement_set, oracle_view

    rs = load_requirement_set(HERE / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml")
    req = oracle_view(rs.by_id(rid))
    log = SignalLog.from_csv(RUNS / f"signals_{scn}.csv", TS)
    checks = evaluate_trip_requirement(req, log)
    trip = next(c for c in checks if c.check_id == "CHK-TRIP-LATENCY")
    assert trip.verdict == PASS and trip.basis == "assumed"
    assert trip.measured["trip_time_s"] == pytest.approx(EXPECTED[scn][0], abs=1e-9)


def test_oracle_package_never_imports_dut():
    """Independence guard: bms_core.oracle must not import DUT configuration code.

    Checks import statements only (docstrings may *describe* the rule).
    """
    import ast

    src_dir = HERE / "bms_core" / "oracle"
    banned = ("bms_core.dut", "dut_params", "bms_core.harness_a")
    for p in src_dir.glob("*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            for n in names:
                assert not any(n.startswith(b) for b in banned), f"{p.name} imports {n}"
        # the oracle must not open DUT config files either (string literals, not prose)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value.endswith("dut_params.json") or node.value.startswith("dut/"):
                    raise AssertionError(f"{p.name} references a DUT config path: {node.value!r}")
