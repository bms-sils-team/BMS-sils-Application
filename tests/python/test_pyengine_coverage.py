"""Code coverage of the firmware in runs of the Python engine (bms_core/pyengine/coverage.py, M5 of 2026-11-22).

The criteria fixed before the first measurement (plan B2): the logs of a run with the instrumented DLL equal those with
the plain DLL byte for byte; the report of MATLAB runs is unchanged (tests/python/test_app_pyengine.py and
test_report.py); coverage of another tool is never merged with Simulink Coverage. As a cross-check, the MC/DC of two
recorded runs equals the one Simulink Coverage recorded for them.

Without the clang of llvm-mingw these tests skip (the reason names BMS_CLANG_ROOT).
"""

import json
import shutil
from pathlib import Path

import jsonschema
import pytest

from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc
from bms_core.pyengine.adapter import run_job_python
from bms_core.pyengine.coverage import CoverageError, union

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "suite1" / "runs"
REFS = ("RUN-20261110-0002", "RUN-20261110-0006")
SCHEMA = json.loads((ROOT / "contracts" / "result_json" / "1" / "result.schema.json").read_text(encoding="utf-8"))
REQSET = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"

HAVE_CLANG = dbc.find_clang() is not None
HAVE_MSVC = db.find_vcvars()[0] is not None
pytestmark = pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


def _run(ref: str, out: Path, *, toolchain: str = "clang", coverage: bool = True) -> tuple:
    out.mkdir(parents=True)
    job = json.loads((RUNS / ref / "job.json").read_text(encoding="utf-8-sig"))
    job["sim"] = {"coverage": coverage}
    (out / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return out, run_job_python(out / "job.json", out, in_process=True, toolchain=toolchain)


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    root = tmp_path_factory.mktemp("coverage_runs")
    made = {ref: _run(ref, root / ref) for ref in REFS}
    made["plain"] = _run(REFS[0], root / "plain", coverage=False)
    return made


@pytest.mark.parametrize("ref", REFS)
def test_a_clang_run_measures_llvm_coverage_of_the_job_sources(runs, ref):
    out, res = runs[ref]
    assert res["engine_status"] == "ok", res.get("error_reason")
    jsonschema.validate(res, SCHEMA)
    cov = res["coverage"]
    assert cov["status"] == "ok" and cov["tool"] == "llvm", cov
    assert [f["file"] for f in cov["files"]] == ["bms_protection_v2.c"]
    row = cov["files"][0]
    for metric in ("line", "region", "branch", "mcdc", "function"):
        assert 0 <= row[metric]["executed"] <= row[metric]["total"] and row[metric]["total"] > 0, metric
    simulink = json.loads((RUNS / ref / "result.json").read_text(encoding="utf-8-sig"))["coverage"]["files"]
    assert row["mcdc"] == simulink["mcdc"]                     # the same MC/DC conditions, counted by two tools
    for name in ("html", "profile", "binary"):
        assert (out / cov[name]).is_file(), name
    assert not (out / "coverage" / "dut.profraw").exists()


def test_the_instrumented_dll_gives_the_logs_of_the_plain_one(runs):
    (cov_out, cov_res), (plain_out, plain_res) = runs[REFS[0]], runs["plain"]
    assert "coverage" not in plain_res
    assert cov_res["kernel"]["dut_dll"]["sha256"] != plain_res["kernel"]["dut_dll"]["sha256"]
    for name in ("signals.csv", "plant.csv"):
        assert (cov_out / name).read_bytes() == (plain_out / name).read_bytes(), name


@needs_msvc
def test_a_run_with_an_msvc_dll_says_why_it_has_no_coverage(tmp_path):
    _out, res = _run(REFS[0], tmp_path / "msvc", toolchain="msvc")
    assert res["engine_status"] == "ok"
    assert res["coverage"]["status"] == "error" and res["coverage"]["tool"] == "llvm"
    assert res["coverage"]["error"].startswith("not measured: the firmware DLL of this run (msvc build) has no coverage")
    jsonschema.validate(res, SCHEMA)


def test_the_union_merges_the_runs_of_one_build_and_refuses_two_builds(runs, tmp_path, capsys):
    from bms_core import cli

    a, b, plain = runs[REFS[0]][0], runs[REFS[1]][0], runs["plain"][0]
    out = tmp_path / "union"
    code = cli.main(["coverage", "--tool", "llvm", "--run", str(a), str(b), str(plain), "--out", str(out)])
    assert code == 0, capsys.readouterr()
    u = json.loads((out / "coverage_union_llvm.json").read_text(encoding="utf-8"))
    assert u["tool"] == "llvm" and u["n_runs"] == 2 and u["skipped_runs"] == ["plain"]
    assert u["runs"] == [str(a.resolve()), str(b.resolve())]
    one = runs[REFS[0]][1]["coverage"]["files"][0]["mcdc"]["executed"]
    assert u["files"][0]["mcdc"]["executed"] >= one and (out / "llvm" / "index.html").is_file()
    other = tmp_path / "other"
    shutil.copytree(b, other)
    shutil.copyfile(runs["plain"][1]["kernel"]["dut_dll"]["path"], other / "coverage" / "dut.dll")
    with pytest.raises(CoverageError, match="2 different firmware DLLs"):
        union([a, other], tmp_path / "refused")


def test_the_report_shows_llvm_coverage_by_its_tool(tmp_path, capsys):
    """Two closed-loop runs of the command line (run-b --adapter python --toolchain clang: judged, with a run record)
    and their union in the report, each under its own tool."""
    from bms_core import cli
    from bms_core.report import build_report

    for scenario in ("SCN-COV-CL-301", "SCN-OCD-CL-302"):
        code = cli.main(["run-b", str(ROOT / "scenarios" / "examples" / f"{scenario}.yaml"), "--reqset", str(REQSET),
                         "--adapter", "python", "--toolchain", "clang", "--out", str(tmp_path / "runs")])
        assert code in (0, 1), capsys.readouterr().out
    a, b = sorted((tmp_path / "runs").glob("RUN-*"))
    union([a, b], tmp_path / "union")
    html = Path(build_report(out=tmp_path / "report.html", runs=[a, b], reqset=REQSET,
                             coverage_union_llvm=tmp_path / "union" / "coverage_union_llvm.json")).read_text(encoding="utf-8")
    assert html.count("(LLVM source-based coverage)") == 2      # the line of each run, with the metrics of LLVM
    assert "5c. Structural coverage of the DUT source, LLVM (union over 2 closed-loop runs of the Python engine)" in html
    assert "clang of llvm-mingw x64 with the same floating-point rules" in html
    only_a = Path(build_report(out=tmp_path / "report_a.html", runs=[a], reqset=REQSET,
                               coverage_union_llvm=tmp_path / "union" / "coverage_union_llvm.json")).read_text(encoding="utf-8")
    assert "5c." not in only_a                                # merged over a run that is not in this report
