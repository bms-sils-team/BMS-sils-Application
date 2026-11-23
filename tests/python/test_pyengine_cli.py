"""The Python engine through the command line and tier_b (run-b --adapter python [--toolchain clang])."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc
from bms_core.tier_b import host_compile_check

ROOT = Path(__file__).resolve().parents[2]
RUNB = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
HAVE_MSVC = db.find_vcvars()[0] is not None
HAVE_CLANG = dbc.find_clang() is not None


def _check_keys(record: dict) -> list:
    return [(c["check_id"], c["req_id"], c["verdict"], c["reason_code"]) for c in record["results"]["checks"]]


def _run_b(tmp_path: Path, *extra: str) -> dict:
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    out = tmp_path / "out"
    subprocess.run([sys.executable, "-P", "-m", "bms_core", "run-b", "scenarios/examples/SCN-COV-CL-301.yaml",
                    "--reqset", "requirements/REQSET-M50T-3S4P-V0.yaml", "--adapter", "python", "--out", str(out), *extra],
                   cwd=str(ROOT), env=env, capture_output=True, timeout=600)
    runs = sorted(out.glob("RUN-*/run_record.json"))
    assert runs, f"run-b wrote no run record into {out}"
    return json.loads(runs[-1].read_text(encoding="utf-8"))


@pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
def test_run_b_with_the_python_engine_judges_like_the_recorded_matlab_run(tmp_path):
    rec = _run_b(tmp_path)
    ref = json.loads((RUNB / "run_record.json").read_text(encoding="utf-8"))
    assert rec["engine"]["engine_status"] == "ok" and rec["engine"]["solver"]["name"] == "bms_pyengine"
    assert rec["results"]["verdict"] == ref["results"]["verdict"]
    assert _check_keys(rec) == _check_keys(ref)


@pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
def test_run_b_with_clang_built_firmware_judges_the_same(tmp_path):
    rec = _run_b(tmp_path, "--toolchain", "clang")
    ref = json.loads((RUNB / "run_record.json").read_text(encoding="utf-8"))
    assert rec["engine"]["kernel"]["dut_dll"]["toolchain"] == "clang"
    assert (rec["dut"].get("host_build") or {}).get("record", {}).get("builder", {}).get("module") == "bms_core.dut_build_clang"
    assert rec["results"]["verdict"] == ref["results"]["verdict"]
    assert _check_keys(rec) == _check_keys(ref)


@pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
def test_the_host_compile_check_can_use_clang():
    src = [ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"]
    res = host_compile_check(src, [ROOT / "dut" / "interface"], "bms_dut_step_v2", toolchain="clang")
    assert res["status"] == "ok", res["reason"]
    assert res["record"]["builder"]["module"] == "bms_core.dut_build_clang"
