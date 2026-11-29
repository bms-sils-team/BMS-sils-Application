"""Failure semantics of the DUT build and interface (gaps G2 and G3): a problem of the DUT build or interface is never
a FAIL of the DUT's logic and never a PASS. It is INCONCLUSIVE with a DUT_* reason code (one CHK-DUT check per
scenario), the suite and run records are still written, there is no traceback, and the CLI exit code is 3, not FAIL's 1.

Tier A (bms_core/evidence/suite.py run_suite and its DUT check open_dut, cli run / suite): a missing, empty or foreign DLL, a DLL
without the entry, a v2 configuration on a v1 DLL (no silent fallback), a failed or mismatching build record, a call
into the DUT that raises. Tier B (bms_core/tier_b.py run_tier_b, cli run-b / suite-b): the pre-flight finds a missing
descriptor file and a failing host compile check before MATLAB starts; the engine's error classes map to the same codes.
MATLAB is never started here (fake adapters); the cases that need the MSVC host compiler skip without it.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import bms_core.adapters as adapters
import bms_core.evidence.suite as suite_mod
import bms_core.tier_b as tier_b
from bms_core.cli import EXIT_DUT, EXIT_FAIL, EXIT_OK, EXIT_USAGE, exit_code, main
from bms_core.evidence.suite import (DUT_BUILD_FAILED, DUT_CHECK_ID, DUT_INTERFACE, DUT_MISSING_SOURCE, DUT_RECORD_MISMATCH,
                                     run_suite)
from bms_core.harness_a import DutConfig
from bms_core.harness_a.dll_runner import DEFAULT_DLL, DEFAULT_DLL_V1_AS_V2, DEFAULT_DLL_V2
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import ScenarioSpec

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
POC = ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml"
PARAMS_V2 = ROOT / "dut" / "dut_params_v2.json"
TIER_A = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0"
SCN_A = [TIER_A / "SCN-COV-THR-AT-01.yaml", TIER_A / "SCN-OCD-THR-AT-01.yaml"]
# SCN-B as the recorded run ran it: generated on stage S5 (a byte copy, kept when scenarios/generated_b was regenerated on
# the shipped stage S7 on 2026-11-30, so that the scenario and its recording stay of one stage)
SCN_B = ROOT / "tests" / "fixtures" / "generated_b_s5" / "REQSET-M50T-3S4P-V0" / "SCN-CL-OCD-STEP-01.yaml"
RUN_B = ROOT / "tests" / "fixtures" / "rejudge" / "closed_loop_3s4p" / "RUN-20261103-0008"     # the recorded run of SCN-B
TEAM_FW = ROOT / "tests" / "fixtures" / "team_fw"
DESC_V2 = ROOT / "dut" / "dut_v2_example.json"
needs_v2 = pytest.mark.skipif(not DEFAULT_DLL_V2.exists(), reason="v2 DUT DLL not built")
needs_v1 = pytest.mark.skipif(not DEFAULT_DLL.exists(), reason="v1 DUT DLL not built")
needs_both = pytest.mark.skipif(not (DEFAULT_DLL_V2.exists() and DEFAULT_DLL_V1_AS_V2.exists()), reason="v2 DUT DLLs not built")


def _toolchain() -> bool:
    try:
        from bms_core.dut_build import get_toolchain
        get_toolchain()
        return True
    except Exception:  # noqa: BLE001 - no module, no compiler: the host-compiler cases skip
        return False


needs_msvc = pytest.mark.skipif(not (_toolchain() and TEAM_FW.is_dir()), reason="MSVC x64 or the team firmware fixtures missing")


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


@pytest.fixture(scope="module")
def cfg_v2():
    p = json.loads(PARAMS_V2.read_text(encoding="utf-8"))
    return DutConfig.from_flat(p["thresholds"], p["delays"])


@pytest.fixture(scope="module")
def specs():
    return [ScenarioSpec.load(p) for p in SCN_A]


def _all_dut(sr, code: str) -> str:
    """Every scenario: one CHK-DUT INCONCLUSIVE with ``code``; returns the reason line."""
    assert sr.counts == {INCONCLUSIVE: len(sr.results)}
    for r in sr.results:
        assert [(c["check_id"], c["verdict"], c["reason_code"]) for c in r.checks] == [(DUT_CHECK_ID, INCONCLUSIVE, code)], r.scenario_id
        assert r.reason_codes == [code] and r.ticks == 0 and r.checks[0]["req_id"] == ",".join(r.verifies)
    assert sr.dut_problem["reason_code"] == code and sr.dut_problem_codes == [code]
    assert "\n" not in sr.dut_problem["reason"]
    return sr.dut_problem["reason"]


# ============================================================================= Tier A
def test_missing_dll_gives_a_written_inconclusive_suite(tmp_path, rs, cfg_v2, specs):
    out = tmp_path / "SUITE" / "suite_result.json"
    sr = run_suite(specs, rs, cfg_v2, tmp_path / "bms_dut_v2.dll", out=out)
    assert "not found" in _all_dut(sr, DUT_BUILD_FAILED)
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["counts"] == {INCONCLUSIVE: 2} and d["dut_problem"]["reason_code"] == DUT_BUILD_FAILED and d["dut_dll_sha256"] == ""
    # per requirement: not assessed as PASS or FAIL anywhere
    assert all(t[PASS] == t[FAIL] == 0 for t in d["traceability"].values())


@pytest.mark.parametrize("content, words", [(b"", "empty"), (b"this is not a DLL", "")])
def test_empty_or_foreign_file_is_a_build_problem(tmp_path, rs, cfg_v2, specs, content, words):
    dll = tmp_path / "bms_dut_v2.dll"
    dll.write_bytes(content)
    reason = _all_dut(run_suite(specs, rs, cfg_v2, dll), DUT_BUILD_FAILED)
    assert words in reason


@pytest.mark.parametrize("status, code", [("build_failed", DUT_BUILD_FAILED), ("interface_failed", DUT_INTERFACE),
                                          ("toolchain_missing", DUT_BUILD_FAILED)])
def test_a_failed_build_record_is_never_judged(tmp_path, rs, cfg_v2, specs, status, code):
    why = {"build_failed": "build failed: team.c(7): fatal error C1083: cannot open include file 'stm32f4xx_hal.h'",
           "interface_failed": "interface check failed: team.c(118): warning C4028 (treated as error): formal parameter 1 different",
           "toolchain_missing": "no MSVC x64 toolchain: vswhere.exe was not found"}[status]
    rec = {"status": status, "name": "bms_dut_v2", "entry": "bms_dut_step_v2", "dll": None, "reason": why}
    (tmp_path / "build_record.json").write_text(json.dumps(rec), encoding="utf-8")
    assert _all_dut(run_suite(specs, rs, cfg_v2, tmp_path / "bms_dut_v2.dll"), code) == why
    if DEFAULT_DLL_V2.exists():         # a DLL left over from an earlier build: still refused (G1: stale DLL, verdict PASS)
        shutil.copyfile(DEFAULT_DLL_V2, tmp_path / "bms_dut_v2.dll")
        assert "not a product of that build" in _all_dut(run_suite(specs, rs, cfg_v2, tmp_path / "bms_dut_v2.dll"), code)


@needs_both
def test_a_build_record_that_does_not_describe_the_dll_is_refused(tmp_path, rs, cfg_v2, specs):
    dll = tmp_path / "bms_dut_v2.dll"
    shutil.copyfile(DEFAULT_DLL_V2, dll)
    rec_file = tmp_path / "build_record.json"
    # contract record whose DLL hash is another one
    rec_file.write_text(json.dumps({"status": "ok", "name": "bms_dut_v2", "entry": "bms_dut_step_v2",
                                    "dll": {"path": "bms_dut_v2.dll", "sha256": "0" * 64}}), encoding="utf-8")
    _all_dut(run_suite(specs, rs, cfg_v2, dll), DUT_RECORD_MISMATCH)
    # capability check A_run_mismatch_demo: the example's record of tools/build_dut_dll.ps1 next to another DLL
    shutil.copyfile(DEFAULT_DLL_V2.parent / "build_record.json", rec_file)
    shutil.copyfile(DEFAULT_DLL_V1_AS_V2, dll)
    _all_dut(run_suite(specs, rs, cfg_v2, dll), DUT_RECORD_MISMATCH)
    # a record that cannot be read
    rec_file.write_text("{not json", encoding="utf-8")
    _all_dut(run_suite(specs, rs, cfg_v2, dll), DUT_RECORD_MISMATCH)
    # the shipped record next to its own DLL: judged
    shutil.copyfile(DEFAULT_DLL_V2.parent / "build_record.json", rec_file)
    shutil.copyfile(DEFAULT_DLL_V2, dll)
    sr = run_suite(specs, rs, cfg_v2, dll)
    assert sr.counts == {PASS: 2} and sr.dut_problem is None and sr.dut_check["build_record_status"] in ("ok", "legacy")
    # a record of tools/build_dut_dll.ps1 from before the build contract (no status, artifacts list): its hash decides
    import hashlib
    legacy = {"target": "v2", "interface": "bms_dut_step_v2/v2", "artifacts": [{"path": "bms_dut_v2.dll", "sha256": "1" * 64}]}
    rec_file.write_text(json.dumps(legacy), encoding="utf-8")
    _all_dut(run_suite(specs, rs, cfg_v2, dll), DUT_RECORD_MISMATCH)
    legacy["artifacts"][0]["sha256"] = hashlib.sha256(dll.read_bytes()).hexdigest()
    rec_file.write_text(json.dumps(legacy), encoding="utf-8")
    sr = run_suite(specs, rs, cfg_v2, dll)
    assert sr.counts == {PASS: 2} and sr.dut_check["build_record_status"] == "legacy"


@needs_v1
def test_no_entry_and_no_silent_v1_fallback(tmp_path, rs, cfg_v2, specs):
    # a v1 DLL under the v2 name, and under its own name: a v2 configuration never runs it through the v1 entry
    for name in ("bms_dut_v2.dll", "team_bms.dll"):
        dll = tmp_path / name
        shutil.copyfile(DEFAULT_DLL, dll)
        reason = _all_dut(run_suite(specs, rs, cfg_v2, dll), DUT_INTERFACE)
        assert "bms_dut_step_v2" in reason
    # a DLL that exports neither entry (the C runtime next to the Python interpreter)
    crt = next((p for p in (Path(sys.base_prefix) / "vcruntime140.dll", Path(sys.base_prefix) / "python3.dll") if p.is_file()), None)
    if crt is not None:
        shutil.copyfile(crt, tmp_path / "foreign.dll")
        _all_dut(run_suite(specs, rs, cfg_v2, tmp_path / "foreign.dll"), DUT_INTERFACE)
    # the same v1 DLL with a v1 configuration is judged as before
    poc = load_requirement_set(POC)
    cfg_v1 = DutConfig.from_flat([4.20, 4.10, 3.00, 3.20, 40.0, 5.0, -40.0, -5.0], [50, 20, 50, 20, 20, 10, 20, 10])
    sr = run_suite([ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-TIM-INTERRUPT-01.yaml")], poc, cfg_v1, tmp_path / "team_bms.dll")
    assert sr.dut_problem is None and sr.counts == {PASS: 1}


@needs_v2
def test_v1_configuration_on_a_v2_dll_is_an_interface_problem(rs, specs):
    cfg_v1 = DutConfig.from_flat([4.20, 4.10, 3.00, 3.20, 40.0, 5.0, -40.0, -5.0], [50, 20, 50, 20, 20, 10, 20, 10])
    assert "8 thresholds" in _all_dut(run_suite(specs, rs, cfg_v1, DEFAULT_DLL_V2), DUT_INTERFACE)


@needs_v2
def test_a_call_into_the_dut_that_raises_is_inconclusive_for_that_scenario(rs, cfg_v2, specs, monkeypatch):
    real = suite_mod.run_sequence

    def crashing(dll, cfg, stim, **kw):
        if float(stim[-1][2]) != 0.0:          # the OCD scenario (its stimulus drives the current)
            raise OSError("exception: access violation reading 0x0000000000000000")
        return real(dll, cfg, stim, **kw)

    monkeypatch.setattr(suite_mod, "run_sequence", crashing)
    sr = run_suite(specs, rs, cfg_v2, DEFAULT_DLL_V2)
    v = {r.scenario_id: r for r in sr.results}
    assert v["SCN-COV-THR-AT-01"].verdict == PASS
    ocd = v["SCN-OCD-THR-AT-01"]
    assert ocd.verdict == INCONCLUSIVE and ocd.reason_codes == [DUT_INTERFACE] and "access violation" in ocd.checks[0]["reason"]
    assert sr.dut_problem is None and sr.dut_problem_codes == [DUT_INTERFACE]


def test_exit_codes():
    assert exit_code([PASS, INCONCLUSIVE]) == EXIT_OK
    assert exit_code([INCONCLUSIVE], [{"verdict": INCONCLUSIVE, "reason_code": "NOT_APPLICABLE"}]) == EXIT_OK
    assert exit_code([INCONCLUSIVE], [{"verdict": INCONCLUSIVE, "reason_code": "PLANT_UNVALIDATED"}]) == EXIT_OK
    for code in (DUT_BUILD_FAILED, DUT_INTERFACE, DUT_MISSING_SOURCE, DUT_RECORD_MISMATCH):
        assert exit_code([INCONCLUSIVE], [{"verdict": INCONCLUSIVE, "reason_code": code}]) == EXIT_DUT
    assert exit_code([FAIL, INCONCLUSIVE], [{"verdict": INCONCLUSIVE, "reason_code": DUT_INTERFACE}]) == EXIT_FAIL
    assert (EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_DUT) == (0, 1, 2, 3)


def test_cli_suite_and_run_with_a_missing_dll_write_their_records(tmp_path, capsys):
    missing = tmp_path / "team" / "bms_dut_v2.dll"
    out = tmp_path / "SUITE" / "suite_result.json"
    rc = main(["suite", *map(str, SCN_A), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2), "--dll", str(missing), "--out", str(out)])
    printed = capsys.readouterr().out
    assert rc == EXIT_DUT and "DUT problem DUT_BUILD_FAILED" in printed
    lines = [json.loads(x) for x in out.with_suffix(".jsonl").read_text(encoding="utf-8").splitlines()]
    assert [x["reason_codes"] for x in lines] == [[DUT_BUILD_FAILED]] * 2 and {x["verdict"] for x in lines} == {INCONCLUSIVE}
    assert json.loads(out.read_text(encoding="utf-8"))["dut_problem"]["reason_code"] == DUT_BUILD_FAILED
    rc = main(["run", str(SCN_A[0]), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2), "--dll", str(missing),
               "--out", str(tmp_path / "runs")])
    assert rc == EXIT_DUT
    (run_dir,) = list((tmp_path / "runs").glob("RUN-*"))
    rec = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8"))
    assert rec["results"]["verdict"] == INCONCLUSIVE and rec["dut"]["problem"]["reason_code"] == DUT_BUILD_FAILED
    assert [c["check_id"] for c in rec["results"]["checks"]] == [DUT_CHECK_ID] and rec["dut"]["dll_sha256"] is None
    assert not (run_dir / "signals.csv").exists()


@needs_v2
def test_cli_exit_codes_for_pass_and_fail(tmp_path):
    out = tmp_path / "ok" / "suite_result.json"
    assert main(["suite", *map(str, SCN_A), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2), "--out", str(out)]) == EXIT_OK
    p = json.loads(PARAMS_V2.read_text(encoding="utf-8"))
    p["thresholds"][0] = 4.25                     # a DUT configured off the requirement: COV never trips at 4.20 V
    bad = tmp_path / "params_bad.json"
    bad.write_text(json.dumps(p), encoding="utf-8")
    out = tmp_path / "bad" / "suite_result.json"
    assert main(["suite", *map(str, SCN_A), "--reqset", str(M50T), "--dut-params", str(bad), "--out", str(out)]) == EXIT_FAIL
    assert main(["run", str(SCN_A[0]), "--reqset", str(M50T), "--dut-params", str(bad), "--out", str(tmp_path / "runs")]) == EXIT_FAIL
    assert main(["run", str(SCN_A[1]), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2), "--np", "3",
                 "--out", str(tmp_path / "runs")]) == EXIT_OK            # NOT_APPLICABLE: INCONCLUSIVE, finished, no FAIL


def test_usage_errors_and_unexpected_errors_never_exit_1(tmp_path, monkeypatch, capsys):
    import bms_core.cli as cli
    assert main(["suite", str(SCN_A[0]), "--reqset", str(M50T), "--dut-params", str(tmp_path / "nope.json")]) == EXIT_USAGE
    (tmp_path / "short.json").write_text(json.dumps({"thresholds": [1.0] * 7, "delays": [1] * 7}), encoding="utf-8")
    assert main(["suite", str(SCN_A[0]), "--reqset", str(M50T), "--dut-params", str(tmp_path / "short.json")]) == EXIT_USAGE
    assert "DUT params" in capsys.readouterr().err

    def boom(args):
        raise RuntimeError("internal")
    monkeypatch.setattr(cli, "cmd_report", boom)
    assert main(["report", "--out", str(tmp_path / "r.html")]) == EXIT_USAGE
    assert "RuntimeError: internal" in capsys.readouterr().err


@needs_msvc
def test_a_failed_rebuild_never_leaves_a_dll_that_is_judged(tmp_path, rs, cfg_v2, specs):
    """Capability check A_stale_after_failed_build: the correct copy is built, then code that does not compile is built
    into the same folder. The old DLL must not be judged (it gave 167 PASS)."""
    from bms_core.dut_build import build_dut
    out = tmp_path / "build"
    ok = build_dut([TEAM_FW / "ok" / "Core" / "Src" / "team_bms_protect.c"], [TEAM_FW / "ok" / "Core" / "Inc"], out)
    assert ok.status == "ok" and run_suite(specs, rs, cfg_v2, out / "bms_dut_v2.dll").counts == {PASS: 2}
    bad = build_dut([TEAM_FW / "broken_hal" / "Core" / "Src" / "team_bms_protect.c"], [TEAM_FW / "broken_hal" / "Core" / "Inc"], out)
    assert bad.status == "build_failed"
    assert "C1083" in _all_dut(run_suite(specs, rs, cfg_v2, out / "bms_dut_v2.dll"), DUT_BUILD_FAILED)


@needs_msvc
def test_a_signature_mismatch_is_inconclusive_not_a_logic_fail(tmp_path, rs, cfg_v2, specs):
    """Capability check A_sigmismatch (inputs declared double): it ran and gave 170 logic FAILs; now the build refuses it."""
    from bms_core.dut_build import build_dut
    out = tmp_path / "build"
    res = build_dut([TEAM_FW / "sigmismatch" / "Core" / "Src" / "team_bms_protect.c"], [TEAM_FW / "sigmismatch" / "Core" / "Inc"], out)
    assert res.status == "interface_failed"
    assert "C4028" in _all_dut(run_suite(specs, rs, cfg_v2, out / "bms_dut_v2.dll"), DUT_INTERFACE)


@needs_msvc
@pytest.mark.parametrize("variant", ["sigmismatch_kr", "sigmismatch_kr_pragma"])
def test_an_old_style_entry_is_inconclusive_not_a_logic_fail(tmp_path, capsys, variant):
    """Final check of 2026-11-09: the entry defined in the old (K&R) style with double inputs and
    '#pragma warning(disable: 4131)' in front of it built 'ok', and the suite over the 174 M50T scenarios gave 170 logic
    FAILs (exit 1). Now its build is interface_failed: the suite writes every scenario INCONCLUSIVE with one CHK-DUT
    check DUT_INTERFACE and exits 3, and so does a single run (with its run record)."""
    from bms_core.dut_build import build_dut
    team = TEAM_FW / variant
    res = build_dut([team / "Core" / "Src" / "team_bms_protect.c"], [team / "Core" / "Inc"], tmp_path / "build")
    assert res.status == "interface_failed" and "old (K&R) style" in res.reason, res.reason
    dll = tmp_path / "build" / "bms_dut_v2.dll"
    out = tmp_path / "SUITE" / "suite_result.json"
    rc = main(["suite", str(TIER_A), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2), "--dll", str(dll), "--out", str(out)])
    assert rc == EXIT_DUT and "DUT problem DUT_INTERFACE" in capsys.readouterr().out
    d = json.loads(out.read_text(encoding="utf-8"))
    assert len(d["results"]) == len(list(TIER_A.glob("*.yaml"))) == 174
    assert d["counts"] == {INCONCLUSIVE: 174} and d["dut_problem"]["reason_code"] == DUT_INTERFACE
    for r in d["results"]:
        assert [(c["check_id"], c["verdict"], c["reason_code"]) for c in r["checks"]] == [(DUT_CHECK_ID, INCONCLUSIVE, DUT_INTERFACE)]
        assert r["reason_codes"] == [DUT_INTERFACE] and "old (K&R) style" in r["checks"][0]["reason"]
    assert all(t[PASS] == t[FAIL] == 0 for t in d["traceability"].values())
    rc = main(["run", str(SCN_A[0]), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2), "--dll", str(dll),
               "--out", str(tmp_path / "runs")])
    assert rc == EXIT_DUT
    (run_dir,) = list((tmp_path / "runs").glob("RUN-*"))
    rec = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8"))
    assert rec["results"]["verdict"] == INCONCLUSIVE and rec["dut"]["problem"]["reason_code"] == DUT_INTERFACE
    capsys.readouterr()


# ============================================================================= Tier A: review of 2026-11-08
BODY_MARK = "    ChannelConfig cfg[BMS_DUT_V2_CHANNELS];\n    float x[BMS_DUT_V2_CHANNELS];\n"
SCN_FAR = TIER_A / "SCN-COV-THR-FAR-01.yaml"           # the only one of these scenarios with max_group_voltage_v > 4.3 V
RUNTIME = {"exit0": ("#include <stdlib.h>\n", "exit(0);", suite_mod.DUT_RUNTIME, "exit code 0"),
           "abort": ("#include <stdlib.h>\n", "abort();", suite_mod.DUT_RUNTIME, "the DUT ended the worker process"),
           "hang": ("", "volatile int spin = 1; while (spin) { }", suite_mod.DUT_RUNTIME, "did not return within"),
           "crash": ("", "*(volatile int *)0 = 1;", DUT_INTERFACE, "access violation")}


def _ok_with(tmp_path: Path, name: str, include: str, statement: str) -> Path:
    """The ok team copy with one statement run when max_group_voltage_v > 4.3 V (e.g. an Error_Handler stub), built."""
    from bms_core.dut_build import build_dut
    team = tmp_path / name
    shutil.copytree(TEAM_FW / "ok", team)
    src = team / "Core" / "Src" / "team_bms_protect.c"
    text = src.read_text(encoding="utf-8")
    text = text.replace("#include <stddef.h>\n", "#include <stddef.h>\n" + include, 1)
    text = text.replace(BODY_MARK, BODY_MARK + f"    if (max_group_voltage_v > 4.3f) {{ {statement} }}\n", 1)
    src.write_text(text, encoding="utf-8")
    res = build_dut([src], [team / "Core" / "Inc"], tmp_path / f"{name}_build")
    assert res.ok, res.reason
    return res.dll


@pytest.fixture(scope="module")
def runtime_dlls(tmp_path_factory):
    if not (_toolchain() and TEAM_FW.is_dir()):
        pytest.skip("MSVC x64 or the team firmware fixtures missing")
    root = tmp_path_factory.mktemp("runtime_variants")
    return {k: _ok_with(root, k, inc, stmt) for k, (inc, stmt, _code, _words) in RUNTIME.items()}


@pytest.mark.parametrize("variant", list(RUNTIME))
def test_a_dut_that_ends_or_blocks_its_process_is_inconclusive_for_that_scenario(tmp_path, rs, cfg_v2, runtime_dlls, variant):
    """Review of 2026-11-08: a DUT that called exit(0) ended the CLI suite with exit code 0 and no suite result, abort()
    with 0xC0000409, and an endless loop never returned. The DUT now runs in a worker process: that scenario is
    INCONCLUSIVE (DUT_RUNTIME; an exception raised by the call stays DUT_INTERFACE), the next one runs in a new worker."""
    _inc, _stmt, code, words = RUNTIME[variant]
    specs = [ScenarioSpec.load(SCN_FAR), ScenarioSpec.load(SCN_A[1])]
    out = tmp_path / "suite_result.json"
    sr = run_suite(specs, rs, cfg_v2, runtime_dlls[variant], out=out, time_limit_s=2.0)
    v = {r.scenario_id: r for r in sr.results}
    far = v["SCN-COV-THR-FAR-01"]
    assert far.verdict == INCONCLUSIVE and far.reason_codes == [code], far.checks
    assert [c["check_id"] for c in far.checks] == [DUT_CHECK_ID] and words in far.checks[0]["reason"], far.checks[0]["reason"]
    assert v["SCN-OCD-THR-AT-01"].verdict == PASS                                  # judged in a new worker
    assert sr.dut_problem is None and sr.dut_problem_codes == [code]
    assert sr.dut_check["isolation"]["mode"] == "worker" and sr.dut_check["worker_restarts"] == 1
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["counts"] == {INCONCLUSIVE: 1, PASS: 1}
    import bms_core.cli as cli
    assert cli._suite_exit_code(sr.results) == EXIT_DUT


def test_cli_suite_and_run_survive_a_dut_that_exits_or_hangs(tmp_path, runtime_dlls, monkeypatch, capsys):
    monkeypatch.setenv("BMS_DUT_TIME_LIMIT_S", "2")
    for variant in ("exit0", "hang"):
        out = tmp_path / variant / "suite_result.json"
        rc = main(["suite", str(SCN_FAR), str(SCN_A[1]), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2),
                   "--dll", str(runtime_dlls[variant]), "--out", str(out)])
        assert rc == EXIT_DUT and out.is_file(), (variant, capsys.readouterr())
        d = json.loads(out.read_text(encoding="utf-8"))
        assert d["counts"] == {INCONCLUSIVE: 1, PASS: 1} and d["dut_check"]["isolation"]["time_limit_base_s"] == 2.0
        rc = main(["run", str(SCN_FAR), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2), "--dll", str(runtime_dlls[variant]),
                   "--out", str(tmp_path / variant / "runs")])
        assert rc == EXIT_DUT
        (run_dir,) = list((tmp_path / variant / "runs").glob("RUN-*"))
        rec = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8"))
        assert [(c["check_id"], c["reason_code"]) for c in rec["results"]["checks"]] == [(DUT_CHECK_ID, suite_mod.DUT_RUNTIME)]
        assert rec["dut"]["problem"]["reason_code"] == suite_mod.DUT_RUNTIME and rec["dut"]["isolation"]["mode"] == "worker"
    assert "DUT problem DUT_RUNTIME" in capsys.readouterr().out


def _pid_alive(pid: int) -> bool:
    import ctypes
    k32 = ctypes.windll.kernel32
    handle = k32.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = ctypes.c_ulong()
    try:
        return bool(k32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259     # STILL_ACTIVE
    finally:
        k32.CloseHandle(handle)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process API")
def test_a_worker_never_outlives_the_process_that_started_it(tmp_path, runtime_dlls):
    """A judging process that is killed while its DUT loops (a stopped Streamlit server, a killed CLI) must not leave
    the worker spinning: the worker watches its parent and ends with it."""
    import subprocess
    import time
    script = tmp_path / "parent.py"
    script.write_text(
        "import os, sys, threading, time\n"
        "import numpy as np\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from bms_core.harness_a import DutConfig\n"
        "from bms_core.harness_a.worker import IsolatedDut\n"
        f"d = IsolatedDut({str(runtime_dlls['hang'])!r}, time_limit_base_s=600)\n"
        "print(d.pid, flush=True)\n"
        "cfg = DutConfig.from_flat([4.2, 4.1, 2.5, 2.8, 10.0, 5.0, -26.0, -5.0, 55.0, 50.0, -20.0, -15.0],\n"
        "                          [50, 20, 50, 20, 20, 10, 20, 10, 50, 50, 50, 50])\n"
        "threading.Thread(target=lambda: d.run_sequence(cfg, np.array([[4.4, 3.6, 0.0, 25.0]] * 10)), daemon=True).start()\n"
        "time.sleep(1.5)\n"
        "os._exit(0)\n", encoding="utf-8")
    p = subprocess.run([sys.executable, "-P", str(script)], capture_output=True, text=True, timeout=120)
    pid = int(p.stdout.split()[0])
    deadline = time.time() + 20
    while time.time() < deadline and _pid_alive(pid):
        time.sleep(0.2)
    assert not _pid_alive(pid), f"worker {pid} still running after its parent ended"


@needs_v2
def test_a_harness_error_is_not_blamed_on_the_dut(rs, cfg_v2, specs, monkeypatch):
    """Only a call into the DUT that does not complete is a DUT problem; an error of the harness itself (a stimulus of
    the wrong shape, a configuration error) is raised as it is (an unexpected error, exit code 2), never INCONCLUSIVE
    with a DUT reason code."""
    def broken(dll, cfg, stim, **kw):
        raise ValueError("the harness got a stimulus of the wrong shape")
    monkeypatch.setattr(suite_mod, "run_sequence", broken)
    with pytest.raises(ValueError, match="wrong shape"):
        run_suite(specs, rs, cfg_v2, DEFAULT_DLL_V2)


@needs_v2
def test_the_suite_records_the_bytes_that_were_loaded(rs, cfg_v2, specs):
    import hashlib
    sr = run_suite(specs, rs, cfg_v2, DEFAULT_DLL_V2)
    sha = hashlib.sha256(DEFAULT_DLL_V2.read_bytes()).hexdigest()
    assert sr.dut_dll_sha256 == sha == sr.dut_check["dll_sha256"]
    loaded = Path(sr.dut_check["loaded_path"])
    assert loaded != DEFAULT_DLL_V2 and sha[:16] in loaded.name and hashlib.sha256(loaded.read_bytes()).hexdigest() == sha
    assert sr.dut_check["interface_check"]["state"] == "verified" and sr.dut_check["isolation"]["mode"] == "worker"


def _v2_copy(tmp_path: Path, record: dict | None) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    dll = tmp_path / "bms_dut_v2.dll"
    shutil.copyfile(DEFAULT_DLL_V2, dll)
    if record is not None:
        (tmp_path / "build_record.json").write_text(json.dumps(record), encoding="utf-8")
    return dll


@needs_v2
def test_a_v2_dll_without_proof_of_its_signature_check_is_not_judged(tmp_path, rs, cfg_v2, specs, capsys):
    """Review of 2026-11-08: a hand-built v2 DLL without a build record, or with an ok record written by
    '--interface-header none', was judged (sigmismatch gave 170 logic FAILs). Now it is INCONCLUSIVE DUT_RECORD_MISMATCH
    unless the run explicitly allows unverified DLLs; the suite records which."""
    shipped = json.loads((DEFAULT_DLL_V2.parent / "build_record.json").read_text(encoding="utf-8"))
    if shipped.get("interface_probe") is None:
        pytest.skip("build/dut_v2 was built before the DUT builder 1.1.0: run tools/build_dut_dll.ps1")
    dll = _v2_copy(tmp_path / "none", None)
    reason = _all_dut(run_suite(specs, rs, cfg_v2, dll), DUT_RECORD_MISMATCH)
    assert "not verified" in reason and "no build record" in reason and "--allow-unverified-dll" in reason
    sr = run_suite(specs, rs, cfg_v2, dll, allow_unverified=True)
    assert sr.counts == {PASS: 2} and sr.dut_check["interface_check"] == {
        "state": "unverified", "why": "there is no build record next to it, so its entry signature was never checked",
        "allow_unverified": True}
    out = tmp_path / "cli" / "suite_result.json"
    base = ["suite", *map(str, SCN_A), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2), "--dll", str(dll), "--out", str(out)]
    assert main(base) == EXIT_DUT
    assert main(base + ["--allow-unverified-dll"]) == EXIT_OK
    capsys.readouterr()
    import hashlib
    other = tmp_path / "other_header" / "bms_dut_v2.h"          # a DLL built against another copy of the contract header
    other.parent.mkdir()
    other.write_text((ROOT / "dut" / "interface" / "bms_dut_v2.h").read_text(encoding="utf-8") + "\n#define TEAM_EXTRA 1\n",
                     encoding="utf-8")
    cases = {"built without the interface header": {"interface": {"header": None, "sha256": None, "include_guard": None}},
             "another version of the interface header": {"interface": {**shipped["interface"], "header": other.as_posix(),
                                                                       "sha256": hashlib.sha256(other.read_bytes()).hexdigest()}},
             "before 2026-11-09": {"interface_probe": None, "builder": {"module": "bms_core.dut_build", "version": "1.0.0"}}}
    for words, change in cases.items():
        rec = {**shipped, **change}
        if rec.get("interface_probe") is None:
            rec.pop("interface_probe", None)
        reason = _all_dut(run_suite(specs, rs, cfg_v2, _v2_copy(tmp_path / words.replace(" ", "_"), rec)), DUT_RECORD_MISMATCH)
        assert words in reason, (words, reason)
    sr = run_suite(specs, rs, cfg_v2, _v2_copy(tmp_path / "shipped", shipped))
    assert sr.counts == {PASS: 2} and sr.dut_check["interface_check"]["state"] == "verified"


@needs_v2
@pytest.mark.parametrize("status", ["build_failed", "ok"])
def test_a_dll_left_over_from_a_build_with_another_name_is_not_judged(tmp_path, rs, cfg_v2, specs, status):
    """Review of 2026-11-08 ('rename'): the folder's record describes the last build, which made team_bms.dll; the
    bms_dut_v2.dll next to it was judged as having no record (23 FAIL)."""
    rec = {"status": status, "name": "team_bms", "entry": "bms_dut_step_v2", "reason": "build failed: x.c(7): fatal error C1083",
           "dll": None if status != "ok" else {"path": "team_bms.dll", "sha256": "1" * 64}}
    dll = _v2_copy(tmp_path, rec)
    reason = _all_dut(run_suite(specs, rs, cfg_v2, dll), DUT_RECORD_MISMATCH)
    assert "team_bms.dll" in reason and "left over" in reason
    assert run_suite(specs, rs, cfg_v2, dll).dut_check["build_record_status"] == "other_dll"


@needs_msvc
def test_a_dll_built_from_older_sources_is_not_judged(tmp_path, rs, cfg_v2, specs):
    """Review of 2026-11-08 ('stale_src'): the ok copy was built, then its source replaced by the bad variant without a
    rebuild; the DLL was judged with an ok record (167 PASS) while Tier B compiles the current source."""
    from bms_core.dut_build import build_dut
    team = tmp_path / "team"
    shutil.copytree(TEAM_FW / "ok", team)
    src = team / "Core" / "Src" / "team_bms_protect.c"
    res = build_dut([src], [team / "Core" / "Inc"], tmp_path / "build")
    assert res.ok and run_suite(specs, rs, cfg_v2, res.dll).counts == {PASS: 2}
    src.write_bytes((TEAM_FW / "bad" / "Core" / "Src" / "team_bms_protect.c").read_bytes())
    sr = run_suite(specs, rs, cfg_v2, res.dll)
    assert "team_bms_protect.c changed after the build" in _all_dut(sr, DUT_RECORD_MISMATCH)
    assert sr.dut_check["build_record_status"] == "stale"


# ============================================================================= kill matrix: a mutant that cannot be judged
@needs_v1
def test_a_mutant_whose_dll_cannot_be_judged_is_not_run(tmp_path, capsys):
    """Review of 2026-11-08: a mutant folder with an unloadable DLL was listed as 'survived' (kill rate 33 %, exit 1)."""
    from bms_core.evidence.kill_matrix import discover_mutants, run_kill_matrix, to_markdown
    poc_scn = ROOT / "scenarios" / "generated" / "REQSET-POC-ILLUSTRATIVE"
    scn = tmp_path / "scn"
    scn.mkdir()
    for p in sorted(poc_scn.glob("SCN-COV-THR-*.yaml"))[:3]:
        shutil.copy(p, scn / p.name)
    mdir = tmp_path / "mutants"
    (mdir / "same").mkdir(parents=True)
    shutil.copyfile(DEFAULT_DLL, mdir / "same" / "bms_protection__same.dll")       # behaves like the baseline: survives
    (mdir / "same" / "MUTANT.txt").write_text("same\nno change\n", encoding="utf-8")
    (mdir / "zz_broken").mkdir()
    (mdir / "zz_broken" / "bms_protection__zz_broken.dll").write_bytes(b"not a dll")
    (mdir / "zz_broken" / "MUTANT.txt").write_text("zz_broken\nunloadable DLL\n", encoding="utf-8")
    poc = load_requirement_set(POC)
    params = json.loads((ROOT / "dut" / "dut_params.json").read_text(encoding="utf-8"))
    cfg = DutConfig.from_flat(params["thresholds"], params["delays"])
    rep = run_kill_matrix([ScenarioSpec.load(p) for p in sorted(scn.glob("*.yaml"))], poc, cfg, DEFAULT_DLL, discover_mutants(mdir))
    s = rep["summary"]
    assert (s["mutants"], s["judged"], s["killed"], s["survived"], s["not_run"], s["kill_rate"]) == (2, 1, 0, ["same"], ["zz_broken"], 0.0)
    zz = rep["mutants"]["zz_broken"]
    assert zz["not_run"] is True and zz["killed"] is False and zz["reason_code"] == DUT_BUILD_FAILED
    md = to_markdown(rep)
    assert "| zz_broken | unloadable DLL | not run |" in md and "not run (the DUT check refused" in md
    base = ["mutants", "--reqset", str(POC), "--scenarios", str(scn), "--out", str(tmp_path / "km" / "kill_matrix.json")]
    assert main(base + ["--mutants", str(mdir)]) == EXIT_FAIL                       # a judged mutant survived
    shutil.rmtree(mdir / "same")
    assert main(base + ["--mutants", str(mdir)]) == EXIT_DUT                        # nothing survived, one not run
    from bms_core.report import build_report
    html = build_report(out=tmp_path / "r.html", kill_matrix=tmp_path / "km" / "kill_matrix.json").read_text(encoding="utf-8")
    assert "0 / 0 mutants killed" in html and "not run (DLL refused by the DUT check" in html and "zz_broken (DUT_BUILD_FAILED)" in html
    capsys.readouterr()


# ============================================================================= Tier B pre-flight: review of 2026-11-08
def test_the_closed_loop_drives_the_v2_entry_only(tmp_path, rs, engine):
    """A descriptor with another entry ended as DUT_BUILD_FAILED from the link of the v2 .def; it is an interface problem,
    found before compiling."""
    fake = engine()
    desc = {"entry": "bms_protection_caller_step", "sources": ["dut/Core/Src/bms_protection.c"], "include_dirs": ["dut/Core/Inc"]}
    pf = tier_b.preflight_dut(desc)
    assert pf.problem.reason_code == DUT_INTERFACE and "drives the v2 entry bms_dut_step_v2 only" in pf.problem.reason
    assert pf.host_build is None
    rec = tier_b.run_tier_b(ScenarioSpec.load(SCN_B), rs, desc, _params(), out_dir=tmp_path / "RUN", coverage=False)
    assert "bms_protection_caller_step" in _only_dut_check(rec, DUT_INTERFACE) and fake.calls == 0


@pytest.mark.parametrize("outcome", ["toolchain_missing", "raises"])
def test_without_a_host_compiler_team_firmware_is_not_run(tmp_path, rs, engine, monkeypatch, outcome):
    """Without a host compiler the signature of team firmware cannot be verified, and Simulink only warns on a mismatch:
    the run is INCONCLUSIVE before MATLAB starts. The shipped examples (sources in dut/) still run (see
    test_without_a_host_compiler_matlab_decides)."""
    import bms_core.dut_build as dut_build
    fake = engine()

    def fake_build(sources, include_dirs, out_dir, **kw):
        if outcome == "raises":
            raise RuntimeError("builder bug")
        return SimpleNamespace(status="toolchain_missing", reason="no MSVC x64 toolchain", record={}, log_tail="")
    monkeypatch.setattr(tier_b, "_HOST_CHECKS", {})
    monkeypatch.setattr(dut_build, "build_dut", fake_build)
    team = tmp_path / "team"
    shutil.copytree(TEAM_FW / "ok", team)
    desc = {"entry": "bms_dut_step_v2", "sources": [str(team / "Core" / "Src" / "team_bms_protect.c")],
            "include_dirs": [str(team / "Core" / "Inc")]}
    rec = tier_b.run_tier_b(ScenarioSpec.load(SCN_B), rs, desc, _params(), out_dir=tmp_path / "RUN", coverage=False)
    assert "interface not verifiable" in _only_dut_check(rec, DUT_BUILD_FAILED) and fake.calls == 0
    assert rec["dut"]["interface_verified"] is False
    assert tier_b.platform_example([ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"])
    assert not tier_b.platform_example([team / "Core" / "Src" / "team_bms_protect.c"])


@needs_msvc
@pytest.mark.parametrize("variant", ["exit0", "hang", "crash"])
def test_the_preflight_runs_the_host_build_before_matlab(tmp_path, rs, engine, runtime_dlls, monkeypatch, variant):
    """Review of 2026-11-08: a DUT that hangs or ends the process inside Simulink gave SIMULATION_TIMEOUT after 1200 s or
    SIMULATION_ERROR, exit 0. The pre-flight runs the host build for a few hundred ticks (nominal, every trip and
    recovery threshold, NaN) in a worker process first."""
    fake = engine()
    monkeypatch.setattr(tier_b, "_HOST_CHECKS", {})
    monkeypatch.setenv("BMS_DUT_TIME_LIMIT_S", "2")
    team = runtime_dlls[variant].parents[1] / variant            # the source folder the variant was built from
    desc = {"entry": "bms_dut_step_v2", "sources": [str(team / "Core" / "Src" / "team_bms_protect.c")],
            "include_dirs": [str(team / "Core" / "Inc")]}
    params = _params()
    params["thresholds"][0] = 4.35                    # the smoke run's COV trip level then reaches the DUT's > 4.3 V branch
    rec = tier_b.run_tier_b(ScenarioSpec.load(SCN_B), rs, desc, params, out_dir=tmp_path / "RUN", coverage=False)
    code = RUNTIME[variant][2]
    assert "smoke run of the host-built DUT" in _only_dut_check(rec, code) and fake.calls == 0
    assert rec["dut"]["host_build"]["smoke"]["status"] == "failed"
    ok = tier_b.preflight_dut({**desc, "sources": [str(TEAM_FW / "ok" / "Core" / "Src" / "team_bms_protect.c")],
                               "include_dirs": [str(TEAM_FW / "ok" / "Core" / "Inc")]}, params=params)
    assert ok.problem is None and ok.host_build["smoke"]["status"] == "ok" and ok.interface_verified is True


def _team_copy(tmp_path: Path, comment: str = "") -> dict:
    """A descriptor of a copy of the team firmware fixture that builds, with ``comment`` in front of its source."""
    team = tmp_path / "team"
    shutil.copytree(TEAM_FW / "ok", team)
    src = team / "Core" / "Src" / "team_bms_protect.c"
    if comment:
        src.write_bytes(comment.encode("utf-8") + src.read_bytes())
    return {"entry": "bms_dut_step_v2", "sources": [str(src)], "include_dirs": [str(team / "Core" / "Inc")]}


def test_the_preflight_hands_the_compiler_flags_of_the_descriptor_to_the_host_build(tmp_path, monkeypatch):
    """Sources that need a compiler flag to build at all (files saved as UTF-8 on a Windows with another code page need
    /utf-8) could be built for Tier A with that flag and were then refused by the pre-flight of the closed loop, which
    built with the default flags. A descriptor names its flags; the host build of the pre-flight gets them, a build
    without the key is called as before, and a result is reused only for the same flags."""
    import bms_core.dut_build as dut_build
    seen = []

    def fake_build(sources, include_dirs, out_dir, **kw):
        seen.append(dict(kw))
        return SimpleNamespace(status="build_failed", reason="stopped by the test", record={}, log_tail="", dll=None)

    monkeypatch.setattr(tier_b, "_HOST_CHECKS", {})
    monkeypatch.setattr(dut_build, "build_dut", fake_build)
    desc = _team_copy(tmp_path)
    utf8 = ["/O2", "/fp:precise", "/utf-8"]
    for flags in (None, utf8, "/O2 /utf-8", utf8, None):
        pf = tier_b.preflight_dut(desc if flags is None else {**desc, "flags": flags})
        assert pf.problem.reason_code == DUT_BUILD_FAILED and "stopped by the test" in pf.problem.reason
    entry = {"entry": "bms_dut_step_v2"}
    assert seen == [entry, {**entry, "flags": utf8}, {**entry, "flags": ["/O2", "/utf-8"]}]     # the last two were reused
    assert tier_b.descriptor_flags(desc) == (None, None) and tier_b.descriptor_flags({**desc, "flags": []}) == ([], None)
    # flags that are no list of words: a problem of the descriptor, found before anything is compiled
    for bad in (["/O2", 3], [""], ["/O2 /utf-8"], {"/O2": 1}, 7):
        pf = tier_b.preflight_dut({**desc, "flags": bad})
        assert pf.problem.reason_code == DUT_BUILD_FAILED and "no list of words" in pf.problem.reason, bad
        assert pf.host_build is None
    assert len(seen) == 3


@needs_msvc
def test_a_run_with_flags_in_its_descriptor_is_built_with_them_and_its_job_does_not_carry_them(tmp_path, rs, engine, monkeypatch):
    fake = engine()
    monkeypatch.setattr(tier_b, "_HOST_CHECKS", {})
    desc = {**_team_copy(tmp_path, "/* 보호 로직: a comment saved as UTF-8 */\n"),
            "flags": ["/O2", "/fp:precise", "/utf-8"]}
    rec = tier_b.run_tier_b(ScenarioSpec.load(SCN_B), rs, desc, _params(), out_dir=tmp_path / "RUN", coverage=False)
    assert fake.calls == 1 and rec["dut"]["interface_verified"] is True
    built = rec["dut"]["host_build"]
    assert built["status"] == "ok" and "/utf-8" in built["record"]["flags"] and "/W4" in built["record"]["flags"]
    job = json.loads((tmp_path / "RUN" / "job.json").read_text(encoding="utf-8"))
    assert "flags" not in job["dut"] and job["dut"]["sources"] == desc["sources"]
    # a flag the platform sets itself is a failed build of this DUT, not a check that could not run
    monkeypatch.setattr(tier_b, "_HOST_CHECKS", {})
    rec = tier_b.run_tier_b(ScenarioSpec.load(SCN_B), rs, {**desc, "flags": ["/O2", "/W3"]}, _params(), out_dir=tmp_path / "RUN2",
                            coverage=False)
    assert "'/W3' is set by the platform build rules" in _only_dut_check(rec, DUT_BUILD_FAILED) and fake.calls == 1


# ============================================================================= Tier B
class FakeEngine:
    """Stands in for MATLAB: counts calls; with ``result`` None it returns the recorded OCD-step run (engine ok)."""

    def __init__(self, result=None, raises=None):
        self.calls, self.result, self.raises = 0, result, raises

    def __call__(self, job_file, out_dir, **kw):
        self.calls += 1
        if self.raises is not None:
            raise self.raises
        if self.result is not None:
            return dict(self.result)
        for f in ("signals.csv", "plant.csv", "result.json"):
            shutil.copyfile(RUN_B / f, Path(out_dir) / f)
        return {"engine_status": "ok", "ticks": 101, "cell_stage": "S5"}


@pytest.fixture
def engine(monkeypatch):
    def install(**kw):
        fake = FakeEngine(**kw)
        monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
        monkeypatch.setattr(adapters, "run_job_batch", fake)
        return fake
    return install


def _desc(**change):
    return {**json.loads(DESC_V2.read_text(encoding="utf-8")), **change}


def _params():
    return json.loads(PARAMS_V2.read_text(encoding="utf-8"))


def _only_dut_check(rec: dict, code: str) -> str:
    checks = rec["results"]["checks"]
    assert rec["results"]["verdict"] == INCONCLUSIVE
    assert [(c["check_id"], c["verdict"], c["reason_code"]) for c in checks] == [(DUT_CHECK_ID, INCONCLUSIVE, code)]
    assert rec["dut"]["problem"]["reason_code"] == code
    return checks[0]["reason"]


def test_missing_descriptor_files_are_found_before_matlab(tmp_path, rs, engine):
    """Capability check B_missing_src: a FileNotFoundError after MATLAB ran, no run record, exit 1. Now: found first."""
    fake = engine()
    spec = ScenarioSpec.load(SCN_B)
    cases = {"src": _desc(sources=[str(tmp_path / "team_bms_protekt.c")]),
             "inc": _desc(include_dirs=["dut/interface", str(tmp_path / "no_such_folder")]),
             "none": _desc(sources=[])}
    for name, desc in cases.items():
        out = tmp_path / f"RUN-{name}"
        rec = tier_b.run_tier_b(spec, rs, desc, _params(), out_dir=out, coverage=False)
        assert "not found" in _only_dut_check(rec, DUT_MISSING_SOURCE) or name == "none"
        assert rec["engine"]["engine_status"] == "not_run"
        on_disk = json.loads((out / "run_record.json").read_text(encoding="utf-8"))
        assert on_disk["results"]["checks"] == rec["results"]["checks"]
        assert (out / "job.json").exists() and not (out / "signals.csv").exists()
    assert fake.calls == 0
    assert rec["dut"]["sources_sha256"] is None
    rec = tier_b.run_tier_b(spec, rs, _desc(entry=""), _params(), out_dir=tmp_path / "RUN-entry", coverage=False, host_check=False)
    assert "no entry" in _only_dut_check(rec, DUT_INTERFACE) and fake.calls == 0


@pytest.mark.parametrize("status, code", [("build_failed", DUT_BUILD_FAILED), ("interface_failed", DUT_INTERFACE)])
def test_host_compile_failure_stops_before_matlab(tmp_path, rs, engine, monkeypatch, status, code):
    import bms_core.dut_build as dut_build
    fake, built = engine(), []

    def fake_build(sources, include_dirs, out_dir, **kw):
        built.append(kw.get("entry"))
        return SimpleNamespace(status=status, reason=f"{status.replace('_', ' ')}: team.c(7): error C1083", record={"status": status},
                               log_tail="")
    monkeypatch.setattr(tier_b, "_HOST_CHECKS", {})
    monkeypatch.setattr(dut_build, "build_dut", fake_build)
    spec = ScenarioSpec.load(SCN_B)
    rec = tier_b.run_tier_b(spec, rs, _desc(), _params(), out_dir=tmp_path / "RUN-1", coverage=False)
    assert _only_dut_check(rec, code).startswith("host compile check: ") and fake.calls == 0
    assert rec["dut"]["host_build"]["status"] == status and built == ["bms_dut_step_v2"]
    # the same sources again: the result is reused, nothing is compiled twice
    rec = tier_b.run_tier_b(spec, rs, _desc(), _params(), out_dir=tmp_path / "RUN-2", coverage=False)
    assert rec["dut"]["host_build"]["cached"] is True and len(built) == 1 and fake.calls == 0


@pytest.mark.parametrize("outcome", ["toolchain_missing", "raises"])
def test_without_a_host_compiler_matlab_decides(tmp_path, rs, engine, monkeypatch, outcome):
    import bms_core.dut_build as dut_build
    fake = engine()

    def fake_build(sources, include_dirs, out_dir, **kw):
        if outcome == "raises":
            raise RuntimeError("builder bug")
        return SimpleNamespace(status="toolchain_missing", reason="no MSVC x64 toolchain", record={}, log_tail="")
    monkeypatch.setattr(tier_b, "_HOST_CHECKS", {})
    monkeypatch.setattr(dut_build, "build_dut", fake_build)
    rec = tier_b.run_tier_b(ScenarioSpec.load(SCN_B), rs, _desc(), _params(), out_dir=tmp_path / "RUN", coverage=False)
    assert fake.calls == 1 and rec["results"]["verdict"] == PASS and rec["dut"]["problem"] is None
    assert rec["dut"]["host_build"]["status"] == ("toolchain_missing" if outcome != "raises" else "skipped")


ENGINE_ERRORS = [
    # result.json of the engine with error classes (bms_engine.run_job, 2026-11-06)
    ({"error_class": "dut_build_failed", "error_identifier": "Simulink:CustomCode:CustomCodeLibBuildError",
      "error_reason": "the DUT custom code does not compile: team_bms_protect.c(7): fatal error C1083: cannot open include file 'stm32f4xx_hal.h'",
      "error_compiler_line": "team_bms_protect.c(7): fatal error C1083: ..."}, "CHK-DUT", DUT_BUILD_FAILED, "C1083"),
    ({"error_class": "dut_interface", "error_identifier": "Simulink:CustomCode:CustomCodeUndefinedFcnFilteredOut",
      "error_reason": "the DUT entry bms_dut_step_v2 is not defined in the custom code"}, "CHK-DUT", DUT_INTERFACE, "not defined"),
    ({"error_class": "dut_missing_source", "error_reason": "a DUT source file does not exist: team.c"}, "CHK-DUT", DUT_MISSING_SOURCE, "team.c"),
    # an engine error that is not a DUT problem stays a simulation error, whatever the identifier says
    ({"error_class": "engine_error", "error_identifier": "Simulink:CustomCode:CustomCodeLibBuildError", "error_reason": "x"},
     "CHK-ENGINE", "SIMULATION_ERROR", ""),
    # results written before the classes: the Simulink identifier decides; MATLAB hyperlink tags are removed
    ({"error_identifier": "Simulink:CustomCode:CustomCodeLibBuildError",
      "error": "build error in <a href=\"matlab:SLCC.Utils.OpenConfigureSetAndHighlightParseCC('bms_harness_4s4p')\">custom code</a>"},
     "CHK-DUT", DUT_BUILD_FAILED, "build error in custom code"),
    ({"error_identifier": "Simulink:CustomCode:CustomCodeUndefinedFcnFilteredOut",
      "error": "The specified function 'bms_dut_step_v2' in C Caller block 'bms_harness_4s4p/DUT' is filtered out"},
     "CHK-DUT", DUT_INTERFACE, "filtered out"),
    ({"error_identifier": "Simulink:Engine:NoBlocksInModel", "error": "empty model"}, "CHK-ENGINE", "SIMULATION_ERROR", ""),
]


@pytest.mark.parametrize("fields, check_id, code, words", ENGINE_ERRORS)
def test_engine_errors_of_the_dut_map_to_dut_codes(tmp_path, rs, engine, fields, check_id, code, words):
    fake = engine(result={"engine_status": "error", "error": fields.get("error", "MATLAB error"), **fields})
    rec = tier_b.run_tier_b(ScenarioSpec.load(SCN_B), rs, _desc(), _params(), out_dir=tmp_path / "RUN", coverage=False, host_check=False)
    assert fake.calls == 1
    (c,) = rec["results"]["checks"]
    assert (c["check_id"], c["verdict"], c["reason_code"]) == (check_id, INCONCLUSIVE, code) and words in c["reason"]
    assert "<a " not in c["reason"] and (rec["dut"]["problem"] is None) == (check_id == "CHK-ENGINE")
    if fields.get("error_reason") and check_id == "CHK-DUT":
        assert c["reason"] == fields["error_reason"]
    assert json.loads((tmp_path / "RUN" / "run_record.json").read_text(encoding="utf-8"))["results"]["checks"][0]["reason_code"] == code


@pytest.mark.parametrize("message", [r"MATLAB R2026a not found at C:\nowhere\matlab.exe (set BMS_MATLAB_EXE)",
                                     r"MATLAB R2026a not found at C:\nowhere\matlab.exe"], ids=["with_hint", "without_hint"])
def test_matlab_not_found_is_recorded_and_run_b_ends_with_a_usage_error(tmp_path, engine, capsys, message):
    from bms_core.adapters import MatlabNotFound
    fake = engine(raises=MatlabNotFound(message))
    rc = main(["run-b", str(SCN_B), "--reqset", str(M50T), "--out", str(tmp_path / "runs"), "--no-coverage"])
    err = capsys.readouterr().err
    assert rc == EXIT_USAGE and fake.calls == 1 and "BMS_MATLAB_EXE" in err
    # the hint once: the adapter's own message already has it (final check of 2026-11-09: it was printed twice)
    assert err.count("(set BMS_MATLAB_EXE)") == 1 and "MATLAB R2026a not found at" in err, err
    (run_dir,) = list((tmp_path / "runs").glob("RUN-*"))
    rec = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8"))
    assert [(c["check_id"], c["reason_code"]) for c in rec["results"]["checks"]] == [("CHK-ENGINE", "SIMULATION_ERROR")]


def test_run_b_and_suite_b_with_a_dut_problem_write_every_record_and_exit_3(tmp_path, engine, monkeypatch, capsys):
    import bms_core.cli as cli
    fake = engine()
    desc = tmp_path / "team_desc.json"
    desc.write_text(json.dumps(_desc(sources=[str(tmp_path / "team" / "Core" / "Src" / "team_bms_protect.c")])), encoding="utf-8")
    rc = main(["run-b", str(SCN_B), "--reqset", str(M50T), "--dut-desc", str(desc), "--out", str(tmp_path / "runs_b"), "--no-coverage"])
    assert rc == EXIT_DUT and "DUT problem DUT_MISSING_SOURCE" in capsys.readouterr().out
    (run_dir,) = list((tmp_path / "runs_b").glob("RUN-*"))
    assert json.loads((run_dir / "run_record.json").read_text(encoding="utf-8"))["dut"]["problem"]["reason_code"] == DUT_MISSING_SOURCE
    monkeypatch.setattr(cli, "ROOT", tmp_path)               # suite-b writes its run folders under ROOT/runs
    scen = [str(SCN_B), str(SCN_B.with_name("SCN-CL-OCC-STEP-01.yaml"))]
    rc = main(["suite-b", *scen, "--reqset", str(M50T), "--dut-desc", str(desc), "--dut-params", str(PARAMS_V2),
               "--out", str(tmp_path / "SUITE-B"), "--no-coverage"])
    assert rc == EXIT_DUT and fake.calls == 0
    d = json.loads((tmp_path / "SUITE-B" / "suite_result.json").read_text(encoding="utf-8"))
    assert d["counts"] == {INCONCLUSIVE: 2} and [r["reason_codes"] for r in d["results"]] == [[DUT_MISSING_SOURCE]] * 2
    for r in d["results"]:
        rec = json.loads((tmp_path / "runs" / r["run_id"] / "run_record.json").read_text(encoding="utf-8"))
        assert rec["results"]["checks"] == r["checks"]
    assert len((tmp_path / "SUITE-B" / "suite_result.jsonl").read_text(encoding="utf-8").splitlines()) == 2


def test_a_malformed_descriptor_or_job_never_ends_in_a_traceback(tmp_path, rs, engine):
    fake = engine()
    spec = ScenarioSpec.load(SCN_B)
    rec = tier_b.run_tier_b(spec, rs, {"entry": "bms_dut_step_v2"}, _params(), out_dir=tmp_path / "RUN-1", coverage=False)
    assert "names no source" in _only_dut_check(rec, DUT_MISSING_SOURCE)
    spec_bad = ScenarioSpec.load(SCN_B)
    spec_bad.stimulus = {}
    rec = tier_b.run_tier_b(spec_bad, rs, _desc(), _params(), out_dir=tmp_path / "RUN-2", coverage=False, host_check=False)
    (c,) = rec["results"]["checks"]
    assert (c["check_id"], c["reason_code"]) == ("CHK-SCENARIO", "SCENARIO_INVALID") and fake.calls == 0
    assert (tmp_path / "RUN-2" / "run_record.json").exists()
    spec_bad = ScenarioSpec.load(SCN_B)
    spec_bad.verifies = ["REQ-OCD-TRIP-01", "REQ-NONE-TRIP-01"]
    rec = tier_b.run_tier_b(spec_bad, rs, _desc(), _params(), out_dir=tmp_path / "RUN-3", coverage=False, host_check=False)
    (c,) = rec["results"]["checks"]
    assert (c["check_id"], c["req_id"], c["reason_code"]) == ("CHK-REQ-USABLE", "REQ-NONE-TRIP-01", "REQ_UNKNOWN") and fake.calls == 0


@needs_msvc
@pytest.mark.parametrize("variant, code, words", [("broken_hal", DUT_BUILD_FAILED, "C1083"),
                                                   ("broken_noentry", DUT_INTERFACE, "bms_dut_step_v2"),
                                                   ("sigmismatch", DUT_INTERFACE, "C4028"),
                                                   ("sigmismatch_kr", DUT_INTERFACE, "old (K&R) style"),
                                                   ("sigmismatch_kr_pragma", DUT_INTERFACE, "old (K&R) style"), ("ok", None, "")])
def test_preflight_on_the_capability_check_team_firmware(variant, code, words):
    """The K2 team-firmware variants through the real host compile check, in seconds and without MATLAB; the old-style
    (K&R) entry of the final check of 2026-11-09 too (it passed the pre-flight with interface_verified true)."""
    d = TEAM_FW / variant
    desc = {"entry": "bms_dut_step_v2", "sources": [str(p) for p in sorted((d / "Core" / "Src").glob("*.c"))],
            "include_dirs": [str(d / "Core" / "Inc")]}
    pf = tier_b.preflight_dut(desc)
    if code is None:
        assert pf.problem is None and pf.host_build["status"] == "ok"
    else:
        assert pf.problem.reason_code == code and words in pf.problem.reason, pf.problem
