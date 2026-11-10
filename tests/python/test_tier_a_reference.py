"""Tier A reference results of gate G-A (docs/architecture_modules.md section 8), pinned in the repository.

G-A compares four Tier A suites with their reference results (design section 4.3: "V0 with the v2 DLL 167/7, V0 with
the v1-as-v2 DLL 129/38/7, POC 113/5"). Until S1 two of the references lived only in the git-ignored
runs/_safety_impl/baseline/SUMMARY.json of the lead's laptop. This file pins the three suites through the command line:

* V0 snapshot with the native v2 DLL, dut/dut_params_v2.json, --ns 3 --np 4 --temperature 25: 167 PASS /
  7 INCONCLUSIVE. Its check-level digest is V0_SUITE_DIGEST of test_safety_suite_integration.py (the regression
  baseline taken at 90ef9a5 before the safety layer), read from that file so that the value has one place;
  test_safety_suite_integration.py::test_v0_suite_is_unchanged_without_the_new_inputs pins the same suite through
  bms_core.evidence.run_suite, this file through the command line.
* V0 snapshot with the v1 DUT behind the v2 adapter (build/dut_v1_as_v2), dut/dut_params_v2.json, same conditions:
  129 PASS / 38 FAIL / 7 INCONCLUSIVE. The adapter has no temperature channels, so exactly the scenarios that need an
  OT or UT trip FAIL; every other scenario judges as with the native DUT.
* POC snapshot with the v1 DLL and the command line's default DUT data (dut/dut_params.json), no declared conditions:
  113 PASS / 5 INCONCLUSIVE. test_generated_suite.py pins the same verdicts for a fresh generation with a DUT
  configuration written into that test, so it does not see dut/dut_params.json, the file the gate's run reads.

The fourth suite of G-A, SAFETY-V0 with the native v2 DLL, dut/dut_params_safety_v2.json, same conditions (166 PASS /
8 INCONCLUSIVE), is pinned by test_safety_tier_a.py::test_native_v2_dut_against_the_safety_set (counts and the
INCONCLUSIVE scenarios) and by SAFETY_SUITE_DIGEST in test_safety_suite_integration.py.

Each suite here runs through the command line as the gate runs it (bms_core.cli.main "suite" with --out in a temporary
folder), so the CLI's DUT data, its DLL choice and the declared conditions are part of what is pinned; a suite takes
about a second. Pinned per suite: the exit code, the counts, the FAIL and INCONCLUSIVE scenarios by id, the reasons of
the INCONCLUSIVE verdicts, the verdict digest (the SHA-256 of the sorted lines
"<reqset id> <scenario id> <scenario sha256> <verdict>\\n", which names the verdict that moved) and the check-level
digest (test_safety_suite_integration.suite_digest: every judged field of every result, every check included, the
counts, the traceability and the declared conditions; not the time, the DLL path or the run ids), which changes when
any check's content changes while the verdicts stay.

A difference is a G-A finding: compare the old and the new suite with tools/regression/compare_suites.py and pin new
values only on the team lead's decision.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from bms_core.cli import main
from bms_core.harness_a.dll_runner import DEFAULT_DLL, DEFAULT_DLL_V1_AS_V2, DEFAULT_DLL_V2
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS

ROOT = Path(__file__).resolve().parents[2]
INTEGRATION_TEST = ROOT / "tests" / "python" / "test_safety_suite_integration.py"
# the check-level digest of the V0 suite with the native v2 DLL: one place, test_safety_suite_integration.py
V0_SUITE_DIGEST = re.search(r'(?m)^V0_SUITE_DIGEST = "([0-9a-f]{64})"$',
                            INTEGRATION_TEST.read_text(encoding="utf-8")).group(1)
# test_safety_suite_integration.py: what suite_digest leaves out of a saved suite result (time, DLL path and identity,
# build record, run ids, the applicability rule text)
DIGEST_KEYS = ("reqset_id", "reqset_sha256", "counts", "by_family", "traceability", "traceability_basis",
               "run_conditions")
TEMPERATURE_ROWS = {"REQ-OT-TRIP-01", "REQ-UT-TRIP-01"}
# the scenario variants of each temperature row that need a trip; the v1 DUT behind the adapter never trips on OT or UT
TRIP_VARIANTS = ("CYCLE-X3-01", "INT-DUTYMTRIP-01", "REC-AT-01", "REC-BETWEEN-01", "REC-INTERRUPT-01",
                 "REC-JUSTBEYOND-01", "REC-M-01", "REC-MM1-01", "REC-MP1-01", "SENS-OFFSETMINTO-01", "SENS-QUANT-01",
                 "THR-AT-01", "THR-FAR-01", "THR-JUSTABOVE-01", "TIM-INTERRUPT-01", "TIM-N-01", "TIM-NP1-01",
                 "TIM-ONSETMSHIFT-01")
# designed INCONCLUSIVE: the undefined REQ-FS-AFTER-01 phase after a NaN tick (generator design_conflicts)
DROPOUT_NAN = "SCN-{}-SENS-DROPOUTMNAN-01"
FS_AFTER = "SCN-FS-INPUT-AFTER-01"


@dataclass(frozen=True)
class Reference:
    scenarios: str
    reqset: str
    options: tuple              # DUT data, DLL and declared conditions, as given on the command line
    dll: Path                   # the DLL the suite needs
    exit_code: int
    counts: dict
    fail: tuple
    inconclusive: tuple
    digest: str                 # verdict digest
    checks_digest: str          # check-level digest (suite_digest)

    def argv(self, out: Path) -> list:
        return ["suite", str(ROOT / self.scenarios), "--reqset", str(ROOT / self.reqset), *self.options,
                "--out", str(out)]


REFERENCES = {
    "v0-native-v2-dll": Reference(
        scenarios="scenarios/generated/REQSET-M50T-3S4P-V0",
        reqset="requirements/REQSET-M50T-3S4P-V0.yaml",
        options=("--dut-params", str(ROOT / "dut" / "dut_params_v2.json"), "--ns", "3", "--np", "4",
                 "--temperature", "25"),
        dll=DEFAULT_DLL_V2,
        exit_code=0,
        counts={PASS: 167, INCONCLUSIVE: 7},
        fail=(),
        inconclusive=tuple(DROPOUT_NAN.format(ch) for ch in ("COV", "CUV", "OCC", "OCD", "OT", "UT")) + (FS_AFTER,),
        digest="c6af4579eb148b22085b745893da863ea5409366d2970bfc1a02d5e9fbecedc7",
        checks_digest=V0_SUITE_DIGEST,
    ),
    "v0-v1-dut-behind-v2-adapter": Reference(
        scenarios="scenarios/generated/REQSET-M50T-3S4P-V0",
        reqset="requirements/REQSET-M50T-3S4P-V0.yaml",
        options=("--dut-params", str(ROOT / "dut" / "dut_params_v2.json"), "--dll", str(DEFAULT_DLL_V1_AS_V2),
                 "--ns", "3", "--np", "4", "--temperature", "25"),
        dll=DEFAULT_DLL_V1_AS_V2,
        exit_code=1,
        counts={PASS: 129, FAIL: 38, INCONCLUSIVE: 7},
        fail=("SCN-COMB-OT-OCD-01", "SCN-COMB-UT-COV-01") + tuple(f"SCN-{ch}-{v}" for ch in ("OT", "UT")
                                                                  for v in TRIP_VARIANTS),
        inconclusive=tuple(DROPOUT_NAN.format(ch) for ch in ("COV", "CUV", "OCC", "OCD", "OT", "UT")) + (FS_AFTER,),
        digest="22c2d328f6106d2924b1c4bda85f4b0b7dd94b1a565cf31228c4488dad7a9f43",
        checks_digest="f204cae7f9002b3e6b8527652af33cf0c738607e136a42a12a3c3cc4f7a3cca2",
    ),
    "poc-v1-dll-cli-default-dut-data": Reference(
        scenarios="scenarios/generated/REQSET-POC-ILLUSTRATIVE",
        reqset="requirements/REQSET-POC-ILLUSTRATIVE.yaml",
        options=(),
        dll=DEFAULT_DLL,
        exit_code=0,
        counts={PASS: 113, INCONCLUSIVE: 5},
        fail=(),
        inconclusive=tuple(DROPOUT_NAN.format(ch) for ch in ("COV", "CUV", "OCC", "OCD")) + (FS_AFTER,),
        digest="83186f8b4169822239545bbe493625d1b202fc73d858e606163780716c3750fe",
        checks_digest="f3a917c6653b5aa19e32facaac1363aa1fd97b8b4a84c78235dda0a98a43464d",
    ),
}


def verdict_digest(suite: dict) -> str:
    lines = sorted(f"{suite['reqset_id']} {r['scenario_id']} {r['scenario_sha256']} {r['verdict']}\n"
                   for r in suite["results"])
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def suite_digest(d: dict) -> str:
    """test_safety_suite_integration.suite_digest: the judged content of a saved suite result (DIGEST_KEYS, the
    applicability block without its rule text, every result without its run id, sorted)."""
    body = {k: d.get(k) for k in DIGEST_KEYS}
    body["applicability"] = {k: v for k, v in (d.get("applicability") or {}).items() if k != "rule"}
    body["results"] = sorted(({k: v for k, v in r.items() if k != "run_id"} for r in d["results"]),
                             key=lambda r: (r["scenario_id"], r["scenario_sha256"]))
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _ids(suite: dict, verdict: str) -> list:
    return sorted(r["scenario_id"] for r in suite["results"] if r["verdict"] == verdict)


def _cases():
    return [pytest.param(name, marks=pytest.mark.skipif(not ref.dll.exists(),
                                                        reason=f"{ref.dll} not built (tools/build_dut_dll.ps1)"),
                         id=name) for name, ref in REFERENCES.items()]


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """Each reference suite run once through the command line: {name: (exit code, saved suite_result.json)}."""
    cache = {}

    def run(name: str):
        if name not in cache:
            out = tmp_path_factory.mktemp(name) / "suite_result.json"
            rc = main(REFERENCES[name].argv(out))
            cache[name] = (rc, json.loads(out.read_text(encoding="utf-8")))
        return cache[name]
    return run


@pytest.mark.parametrize("name", _cases())
def test_reference_counts_verdicts_and_digest(name, runs):
    ref = REFERENCES[name]
    rc, suite = runs(name)
    assert suite["counts"] == ref.counts, suite["counts"]
    assert _ids(suite, FAIL) == sorted(ref.fail), {"new FAIL": sorted(set(_ids(suite, FAIL)) - set(ref.fail)),
                                                   "no longer FAIL": sorted(set(ref.fail) - set(_ids(suite, FAIL)))}
    assert _ids(suite, INCONCLUSIVE) == sorted(ref.inconclusive), _ids(suite, INCONCLUSIVE)
    assert rc == ref.exit_code
    assert verdict_digest(suite) == ref.digest, ("same counts and ids, but a verdict or an evidence key moved: compare "
                                                 "the suite with tools/regression/compare_suites.py")
    assert suite_digest(suite) == ref.checks_digest, ("same verdicts, but the content of a check moved (expected or "
                                                      "measured values, reason text, ticks): compare the suite with "
                                                      "tools/regression/compare_suites.py")


@pytest.mark.parametrize("name", _cases())
def test_inconclusive_verdicts_are_the_designed_observations(name, runs):
    """INCONCLUSIVE only for the designed reason: REQ-FS-AFTER-01 does not define the phase after a NaN tick."""
    _, suite = runs(name)
    for r in suite["results"]:
        if r["verdict"] == INCONCLUSIVE:
            reasons = {(c["reason_code"], c["req_id"]) for c in r["checks"] if c["verdict"] == INCONCLUSIVE}
            assert reasons == {("REQ_UNDEFINED", "REQ-FS-AFTER-01")}, (r["scenario_id"], reasons)


@pytest.mark.skipif(not (DEFAULT_DLL_V1_AS_V2.exists() and DEFAULT_DLL_V2.exists()),
                    reason="v1-as-v2 or v2 DLL not built (tools/build_dut_dll.ps1)")
def test_the_adapter_fails_only_on_the_temperature_rows(runs):
    """Independence of the reference: every FAIL of the v1 DUT behind the v2 adapter is a failed OT or UT trip (the
    adapter has no temperature channels); every other scenario judges as with the native DUT."""
    _, suite = runs("v0-v1-dut-behind-v2-adapter")
    _, native = runs("v0-native-v2-dll")
    native_verdicts = {r["scenario_id"]: r["verdict"] for r in native["results"]}
    assert set(native_verdicts) == {r["scenario_id"] for r in suite["results"]}
    for r in suite["results"]:
        if r["verdict"] != FAIL:
            assert r["verdict"] == native_verdicts[r["scenario_id"]], r["scenario_id"]
            continue
        assert TEMPERATURE_ROWS & set(r["verifies"]), r["scenario_id"]
        named = {rid for c in r["checks"] if c["verdict"] == FAIL for rid in str(c["req_id"]).split(",")}
        assert TEMPERATURE_ROWS & named, (r["scenario_id"], sorted(named))
