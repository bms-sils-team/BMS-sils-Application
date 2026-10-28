"""Generated Tier A suite against the known-good DUT (regression gate, plan M2).

With the DUT configured to the values the requirement set states, every generated scenario
must be PASS, or INCONCLUSIVE only for a *designed* reason (the undefined REQ-FS-AFTER-01
phase after a NaN tick). No FAIL may appear. Run this after every DUT or oracle change.
"""

from __future__ import annotations

import collections

import pytest

from bms_core.evidence import run_suite
from bms_core.generator import generate
from bms_core.harness_a import DutConfig
from bms_core.harness_a.dll_runner import DEFAULT_DLL
from bms_core.oracle import FAIL, INCONCLUSIVE
from bms_core.requirements import load_requirement_set, oracle_view

ROOT = DEFAULT_DLL.parents[2]
needs_dll = pytest.mark.skipif(not DEFAULT_DLL.exists(), reason="DUT DLL not built")

# DUT configured to the illustrative set's values (conformance run)
POC_CFG = DutConfig.from_flat([4.20, 4.10, 3.00, 3.20, 40.0, 5.0, -40.0, -5.0], [50, 20, 50, 20, 20, 10, 20, 10])
POC_IDS = ("REQ-COV-TRIP-01-ILL", "REQ-CUV-TRIP-02-ILL", "REQ-OCC-TRIP-01-ILL", "REQ-OCD-TRIP-01-ILL", "REQ-FS-INPUT-01")

# scenario variant -> the only INCONCLUSIVE reason codes it may carry (designed observations)
ALLOWED_INCONCLUSIVE = {"DROPOUT-NAN": {"REQ_UNDEFINED"}, "AFTER": {"REQ_UNDEFINED"}}
EXPECTED_FAMILIES = {"THR": 20, "TIM": 20, "REC": 28, "CYCLE": 4, "INT": 8, "SENS": 24, "COMB": 4, "FS": 10}


def _specs():
    rs = load_requirement_set(ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml")
    return rs, generate([oracle_view(rs.by_id(i)) for i in POC_IDS])


def test_generator_count_and_uniqueness():
    _, specs = _specs()
    ids = [s.id for s in specs]
    assert len(ids) == len(set(ids))
    assert dict(collections.Counter(s.generator["family"] for s in specs)) == EXPECTED_FAMILIES
    assert len(specs) == sum(EXPECTED_FAMILIES.values())


@needs_dll
def test_known_good_dut_passes_generated_suite():
    rs, specs = _specs()
    sr = run_suite(specs, rs, POC_CFG, DEFAULT_DLL)
    fails = [(r.scenario_id, r.reason_codes) for r in sr.results if r.verdict == FAIL]
    assert not fails, f"{len(fails)} FAIL(s): {fails[:10]}"
    inconclusive = [(r.scenario_id, r.variant, sorted({c["reason_code"] for c in r.checks if c["verdict"] == INCONCLUSIVE}))
                    for r in sr.results if r.verdict == INCONCLUSIVE]
    bad = [x for x in inconclusive if set(x[2]) - ALLOWED_INCONCLUSIVE.get(x[1], set())]
    assert not bad, f"unexpected INCONCLUSIVE: {bad[:10]}"
    assert sorted(x[0] for x in inconclusive) == ["SCN-COV-SENS-DROPOUTMNAN-01", "SCN-CUV-SENS-DROPOUTMNAN-01",
                                                   "SCN-FS-INPUT-AFTER-01", "SCN-OCC-SENS-DROPOUTMNAN-01",
                                                   "SCN-OCD-SENS-DROPOUTMNAN-01"]
    assert sr.counts["PASS"] == len(specs) - 5
    # every verified requirement is covered by at least one PASS scenario (traceability)
    tr = sr.traceability()
    assert all(tr[i]["PASS"] > 0 for i in POC_IDS), {i: tr.get(i) for i in POC_IDS}
