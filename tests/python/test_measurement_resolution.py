"""The measurement resolution a DUT declares, in Tier A (decided on 2026-11-21, the asymmetric rule).

A DUT whose firmware reads its inputs through a monitor that rounds (the AFE IC + host MCU example reads 1 mV, 10 mA
and 0.1 K) cannot tell a value one float step from a threshold apart from the threshold. Its descriptor can declare
these steps (``measurement_resolution``). Expectations:
* a declaration names inputs of the contract with finite steps above 0, none coarser than the Tier B tolerance of a
  requirement on that input; run_suite refuses anything else before it runs, and the command line says why;
* a FAIL the declared steps explain becomes INCONCLUSIVE with BELOW_RESOLUTION: the checks of a trip requirement when
  the requirement judged with its band widened to the step has no FAIL, the trace when every mismatching sample lies at
  a tick the steps leave open; every PASS and every other FAIL stays as it is;
* with a declaration the suite gets the RES probes of the verified trip requirements, two steps from each threshold
  (bms_core.generator.resolution_probes), so a defect beyond the steps (a threshold 10 mV or 1 degC off, a recovery
  threshold 50 mV off, a delay one tick short) still FAILs;
* without a declaration nothing changes, and the suite result records a declaration only when there is one;
* the recovery of a band-only condition is INCONCLUSIVE: with BELOW_RESOLUTION when the band is the declared step
  (ambiguous_recovery), with RECOVERY_AMBIGUOUS otherwise (since 2026-11-28, tests/python/test_recovery_band.py;
  an EARLY_RECOVERY FAIL before).
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core.dut_build import build_dut
from bms_core.evidence.suite import resolution_problems, resolution_text, run_suite
from bms_core.harness_a import DutConfig
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2
from bms_core.oracle import FAIL, INCONCLUSIVE, evaluate_trip_requirement
from bms_core.oracle.checks import CHANNELS, SignalLog
from bms_core.requirements import load_requirement_set, oracle_view

ROOT = Path(__file__).resolve().parents[2]
REQSET = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
AFE_DESCRIPTOR = ROOT / "dut" / "dut_afe_host_i2c_example.json"
AFE_STEPS = {"max_group_voltage_v": 0.001, "min_group_voltage_v": 0.001, "pack_current_a": 0.01, "temperature_c": 0.1}

HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


@pytest.fixture(scope="module")
def m50t():
    from bms_core.dut_config import derive_dut_config
    from bms_core.generator import generate
    rs = load_requirement_set(REQSET)
    c = derive_dut_config(rs, temperature_c=25.0, np_cells=4)
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="A")]
    reqs += [oracle_view(rs.by_id("REQ-FS-INPUT-01"))]
    specs = generate(reqs)
    assert len(specs) == 174
    return rs, c, specs


@pytest.fixture(scope="module")
def afe_dll(tmp_path_factory):
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    d = json.loads(AFE_DESCRIPTOR.read_text(encoding="utf-8"))
    r = build_dut([ROOT / s for s in d["sources"]], [ROOT / i for i in d["include_dirs"]],
                  tmp_path_factory.mktemp("afe_resolution"))
    assert r.ok, r.reason
    return r.dll


@pytest.fixture(scope="module")
def reference_dll(tmp_path_factory) -> Path:
    if DEFAULT_DLL_V2.exists():
        return DEFAULT_DLL_V2
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    r = build_dut([ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"], [ROOT / "dut" / "interface"],
                  tmp_path_factory.mktemp("example_v2"))
    assert r.ok, r.reason
    return r.dll


def _cfg(c: dict, **changes) -> DutConfig:
    thresholds, delays = list(c["thresholds"]), list(c["delays"])
    for k, v in changes.get("thresholds", {}).items():
        thresholds[k] = v
    for k, v in changes.get("delays", {}).items():
        delays[k] = v
    return DutConfig.from_flat(thresholds, delays)


# ---------------------------------------------------------------- the declaration

def test_the_afe_descriptor_declares_its_steps_and_they_are_usable(m50t):
    rs, _, _ = m50t
    d = json.loads(AFE_DESCRIPTOR.read_text(encoding="utf-8"))
    assert d["measurement_resolution"] == AFE_STEPS
    assert resolution_problems(AFE_STEPS, rs) == []
    assert resolution_text(AFE_STEPS) == "1 mV (voltages), 10 mA (current), 0.1 degC (temperature)"


@pytest.mark.parametrize("declaration, words", [
    ({}, "must be a mapping"),
    ([0.001], "must be a mapping"),
    ({"cell_voltage_v": 0.001}, "not an input of the contract"),
    ({"pack_current_a": "ten"}, "not a number"),
    ({"pack_current_a": 0.0}, "above 0"),
    ({"pack_current_a": -0.01}, "above 0"),
    ({"temperature_c": float("nan")}, "above 0"),
    ({"max_group_voltage_v": 0.005}, "coarser than the Tier B tolerance"),
    ({"temperature_c": 1.0}, "coarser than the Tier B tolerance"),
])
def test_an_unusable_declaration_is_refused_before_anything_runs(m50t, declaration, words):
    rs, c, specs = m50t
    problems = resolution_problems(declaration, rs)
    assert problems and words in "; ".join(problems)
    with pytest.raises(ValueError, match=words.split()[0]):
        run_suite(specs[:1], rs, _cfg(c), ROOT / "build" / "no_such.dll", measurement_resolution=declaration)


# ---------------------------------------------------------------- the oracle: an ambiguous recovery

def _cov_log(recovery_v: float, recover_after: int) -> SignalLog:
    """10 ticks at 4.0 V, 60 above the COV trip (trip on the 50th), then ``recovery_v`` for 30 ticks; the logged DUT
    trips like the requirement and recovers ``recover_after`` ticks into the recovery part."""
    v = np.array([4.0] * 10 + [4.25] * 60 + [recovery_v] * 30)
    n = len(v)
    tripped = {ch: np.zeros(n, dtype=int) for ch in CHANNELS}
    tripped["COV"][59:70 + recover_after - 1] = 1
    charge = 1 - tripped["COV"]
    return SignalLog(t=np.arange(n) * 0.1, ts_s=0.1,
                     signals={"max_group_voltage_v": v, "min_group_voltage_v": v - 0.01,
                              "pack_current_a": np.zeros(n), "temperature_c": np.full(n, 25.0)},
                     tripped=tripped, charge_enable=charge, discharge_enable=np.ones(n, dtype=int),
                     status=np.zeros(n, dtype=int), fault_mask=tripped["COV"].astype(np.int64))


def test_a_recovery_inside_the_band_of_the_declared_step_carries_its_own_code(m50t):
    rs, _, _ = m50t
    req = oracle_view(rs.by_id("REQ-COV-TRIP-01"))
    banded = {**req, "tolerance": {**req["tolerance"], "threshold_abs_tierA": 0.001}}
    log = _cov_log(4.1004, 20)                 # 0.4 mV above the recovery threshold: a 1 mV reading says 4.100 V
    plain = {c.check_id: c for c in evaluate_trip_requirement(banded, log, tier="A")}
    asked = {c.check_id: c for c in evaluate_trip_requirement(banded, log, tier="A", ambiguous_recovery=True)}
    # until 2026-11-28 the first of the two was (FAIL, "EARLY_RECOVERY"): a recovery inside a band was not judged
    # only when asked for. Since then it is not judged in any band (tests/python/test_recovery_band.py), and asking
    # names the band: the step the DUT declares
    assert (plain["CHK-RECOVERY-LATENCY"].verdict, plain["CHK-RECOVERY-LATENCY"].reason_code) == (INCONCLUSIVE,
                                                                                                 "RECOVERY_AMBIGUOUS")
    assert (asked["CHK-RECOVERY-LATENCY"].verdict, asked["CHK-RECOVERY-LATENCY"].reason_code) == (INCONCLUSIVE,
                                                                                                 "BELOW_RESOLUTION")
    early = {c.check_id: c for c in evaluate_trip_requirement(banded, _cov_log(4.1004, 5), tier="A",
                                                              ambiguous_recovery=True)}
    assert early["CHK-RECOVERY-LATENCY"].verdict == FAIL     # sooner than even the band allows: still a FAIL


# ---------------------------------------------------------------- suites

@needs_msvc
def test_the_afe_example_with_its_declaration_has_no_fail_and_keeps_every_pass(afe_dll, m50t):
    rs, c, specs = m50t
    plain = run_suite(specs, rs, _cfg(c), afe_dll)
    declared = run_suite(specs, rs, _cfg(c), afe_dll, measurement_resolution=AFE_STEPS)
    p = {r.scenario_id: r for r in plain.results}
    d = {r.scenario_id: r for r in declared.results}
    assert Counter(r.verdict for r in p.values()) == {"PASS": 141, "FAIL": 26, "INCONCLUSIVE": 7}
    assert Counter(r.verdict for r in d.values()) == {"PASS": 159, "INCONCLUSIVE": 33}
    probes = {k: r for k, r in d.items() if r.family == "RES"}
    assert len(probes) == 18 and {r.verdict for r in probes.values()} == {"PASS"}       # 3 per channel, all PASS
    assert set(d) - set(p) == set(probes)
    assert {(p[k].verdict, d[k].verdict) for k in p if p[k].verdict != d[k].verdict} == {("FAIL", "INCONCLUSIVE")}
    for k, r in d.items():
        if k in probes:
            continue
        if p[k].verdict == "FAIL":
            assert "BELOW_RESOLUTION" in r.reason_codes, k
            excused = [x for x in r.checks if x["reason_code"] == "BELOW_RESOLUTION"]
            assert excused and all("the exact check gives" in x["reason"] for x in excused), k
        else:
            assert r.checks == p[k].checks, k             # every other result stays as it is, text included
    assert declared.to_dict()["measurement_resolution"] == AFE_STEPS
    assert "measurement_resolution" not in plain.to_dict()


@pytest.mark.parametrize("change, channel, caught_by", [
    ({"thresholds": {0: 4.21}}, "COV", {"SCN-COV-RES-BEYOND-01", "SCN-COV-RES-LATCHED-01"}),   # COV trip 10 mV late
    ({"thresholds": {8: 56.0}}, "OT", {"SCN-OT-RES-BEYOND-01", "SCN-OT-RES-LATCHED-01"}),      # OT trip 1 degC late
    ({"thresholds": {3: 2.75}}, "CUV", {"SCN-CUV-RES-BEYOND-01", "SCN-CUV-RES-LATCHED-01"}),   # CUV recovery 50 mV off
    ({"delays": {0: 49}}, "COV", {"SCN-COV-THR-FAR-01", "SCN-COV-RES-BEYOND-01"}),            # COV delay a tick short
])
def test_a_defect_beyond_the_steps_still_fails(reference_dll, m50t, change, channel, caught_by):
    """The firmware of the native example run with a wrong setting stands for a defective firmware that declares the
    steps of the AFE example: the probes two steps from the thresholds catch it."""
    rs, c, specs = m50t
    mine = [s for s in specs if s.id.startswith(f"SCN-{channel}-")]
    sr = run_suite(mine, rs, _cfg(c, **change), reference_dll, measurement_resolution=AFE_STEPS)
    fails = {r.scenario_id for r in sr.results if r.verdict == "FAIL"}
    assert caught_by <= fails, (sorted(fails), Counter(r.verdict for r in sr.results))
    plain = run_suite(mine, rs, _cfg(c), reference_dll, measurement_resolution=AFE_STEPS)
    assert not [r.scenario_id for r in plain.results if r.verdict == "FAIL"]        # the right setting: no FAIL


def test_without_a_declaration_nothing_changes(reference_dll, m50t):
    rs, c, specs = m50t
    a = run_suite(specs[:40], rs, _cfg(c), reference_dll)
    b = run_suite(specs[:40], rs, _cfg(c), reference_dll, measurement_resolution=None)
    assert [(r.scenario_id, r.verdict, r.checks) for r in a.results] == [(r.scenario_id, r.verdict, r.checks) for r in b.results]
    assert "measurement_resolution" not in b.to_dict()


def test_the_report_names_a_declared_resolution(reference_dll, m50t, tmp_path):
    from bms_core.report.render import build_report
    rs, c, specs = m50t
    with_steps = run_suite(specs[:3], rs, _cfg(c), reference_dll, measurement_resolution=AFE_STEPS,
                           out=tmp_path / "a" / "suite_result.json")
    without = run_suite(specs[:3], rs, _cfg(c), reference_dll, out=tmp_path / "b" / "suite_result.json")
    assert with_steps.to_dict()["measurement_resolution"] == AFE_STEPS and "measurement_resolution" not in without.to_dict()
    html = build_report(out=tmp_path / "a.html", suites=[tmp_path / "a" / "suite_result.json"]).read_text(encoding="utf-8")
    assert ("<strong>Measurement resolution:</strong> the DUT reads its inputs in steps of 1 mV (voltages), 10 mA (current), "
            "0.1 degC (temperature); a FAIL these steps explain is reported INCONCLUSIVE with BELOW_RESOLUTION.") in html
    html = build_report(out=tmp_path / "b.html", suites=[tmp_path / "b" / "suite_result.json"]).read_text(encoding="utf-8")
    assert "Measurement resolution:" not in html


def test_the_command_line_refuses_a_coarse_declaration(tmp_path):
    desc = json.loads(AFE_DESCRIPTOR.read_text(encoding="utf-8"))
    desc["measurement_resolution"] = {"max_group_voltage_v": 0.01}
    f = tmp_path / "coarse.json"
    f.write_text(json.dumps(desc), encoding="utf-8")
    scen = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0" / "SCN-COV-THR-AT-01.yaml"
    r = subprocess.run([sys.executable, "-P", "-m", "bms_core", "suite", str(scen), "--reqset", str(REQSET),
                        "--dut-params", str(ROOT / "dut" / "dut_params_v2.json"), "--dut-desc", str(f),
                        "--out", str(tmp_path / "s" / "suite.json"), "--allow-unverified-dll"],
                       capture_output=True, text=True, cwd=ROOT, timeout=300,
                       env={**__import__("os").environ, "PYTHONPATH": str(ROOT)})
    assert r.returncode == 2, r.stdout + r.stderr
    assert "cannot be used" in r.stderr and "coarser than the Tier B tolerance" in r.stderr


def test_the_command_line_counts_the_probes_it_adds(reference_dll, tmp_path, capsys):
    # the summary line counts every scenario that ran: those of the folder and the probes the declaration adds
    from bms_core.cli import main
    scen = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0" / "SCN-COV-THR-AT-01.yaml"
    common = ["suite", str(scen), "--reqset", str(REQSET), "--dut-params", str(ROOT / "dut" / "dut_params_v2.json"),
              "--dll", str(reference_dll), "--allow-unverified-dll"]
    out = tmp_path / "with" / "suite_result.json"
    code = main(common + ["--dut-desc", str(AFE_DESCRIPTOR), "--out", str(out)])
    text = capsys.readouterr().out
    results = json.loads(out.read_text(encoding="utf-8"))["results"]
    probes = sum(1 for r in results if r["family"] == "RES")
    assert code == 0 and probes > 0 and len(results) == 1 + probes, text
    assert (f"suite: {1 + probes} scenarios (1 of the folder and {probes} probe(s) of the measurement resolution), "
            f"DUT {reference_dll.name} ") in text
    # without a declaration nothing is added and the line names the scenarios of the folder only
    code = main(common + ["--out", str(tmp_path / "without" / "suite_result.json")])
    text = capsys.readouterr().out
    assert code == 0 and f"suite: 1 scenarios, DUT {reference_dll.name} " in text and "probe(s)" not in text
