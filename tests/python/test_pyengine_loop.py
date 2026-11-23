"""The Python closed-loop engine against recorded MATLAB runs, and the files it writes (bms_core/pyengine)."""

import json
import shutil
import sys
from pathlib import Path

import jsonschema
import pytest

from bms_core import dut_build as db
from bms_core.adapters import choose_adapter
from bms_core.pyengine.adapter import run_job_python

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "closed_loop_baseline"
REFS = ROOT / "tests" / "fixtures" / "pyengine_refs"
SCHEMA = ROOT / "contracts" / "result_json" / "1" / "result.schema.json"
sys.path.insert(0, str(ROOT / "tools" / "regression"))
import compare_engines as ce  # noqa: E402

HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")

SPREAD = FIXTURE / "suite1" / "runs" / "RUN-20261110-0002"      # 3S4P with cell deviations, COV trip
NOISE = FIXTURE / "suite2" / "runs" / "RUN-20261110-0020"       # noise fault on the pack current, seed 7
SYNTH = FIXTURE / "suite2" / "runs" / "RUN-20261110-0022"       # synthetic mode
FETS_OFF = REFS / "fets_off_spread_12s"                         # SPREAD with the FETs off at the start, MATLAB


def _run(ref: Path, tmp_path: Path, **kw) -> tuple[Path, dict]:
    out = tmp_path / ref.name
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ref / "job.json", out / "job.json")
    return out, run_job_python(out / "job.json", out, in_process=True, **kw)


def test_auto_never_chooses_the_python_engine():
    assert choose_adapter("python") == "python"
    assert choose_adapter("auto") in ("batch", "engine")


@needs_msvc
@pytest.mark.parametrize("ref", [SPREAD, SYNTH], ids=["spread", "synthetic"])
def test_a_recorded_run_is_reproduced_within_the_tolerances(ref, tmp_path):
    out, res = _run(ref, tmp_path)
    assert res["engine_status"] == "ok", res.get("error_reason")
    job = json.loads((ref / "job.json").read_text(encoding="utf-8-sig"))
    sig = ce.compare_signals(ref, out, [float(x) for x in job["dut"]["params"]["thresholds"]])
    assert sig["ok"] and sig["max_dv"] <= ce.TOL_V and not sig["output_ticks"], sig
    plant = ce.compare_plant(ref, out)
    assert plant["ok"], plant


@needs_msvc
def test_the_noise_run_matches_with_the_matlab_sequence(tmp_path):
    seq = json.loads((REFS / "RUN-20261110-0020.json").read_text(encoding="utf-8"))["noise"]
    out, res = _run(NOISE, tmp_path, noise_override=seq)
    assert res["engine_status"] == "ok"
    assert res["kernel"]["noise"] == [{"signal": "i", "seed": 7, "sigma": res["kernel"]["noise"][0]["sigma"],
                                       "source": "replayed"}]
    job = json.loads((NOISE / "job.json").read_text(encoding="utf-8-sig"))
    sig = ce.compare_signals(NOISE, out, [float(x) for x in job["dut"]["params"]["thresholds"]])
    assert sig["ok"] and sig["max_di"] == 0 and not sig["output_ticks"], sig


@needs_msvc
def test_the_result_follows_the_contract_and_the_logs_are_matlab_text(tmp_path):
    out, res = _run(SPREAD, tmp_path)
    jsonschema.validate(res, json.loads(SCHEMA.read_text(encoding="utf-8")))
    assert res["solver"] == {"name": "bms_pyengine", "max_step_s": 0.002}
    assert res["kernel"]["name"] == "bms_pyengine" and res["kernel"]["heat_losses"] is None
    assert res["kernel"]["dut_dll"]["toolchain"] == "msvc" and len(res["kernel"]["dut_dll"]["sha256"]) == 64
    for name in ("signals.csv", "plant.csv"):
        data = (out / name).read_bytes()
        assert data.endswith(b"\r\n") and b"\n" not in data.replace(b"\r\n", b"")
    head = (out / "signals.csv").read_text(encoding="ascii").splitlines()[0]
    assert head == (SPREAD / "signals.csv").read_text(encoding="ascii").splitlines()[0]


@needs_msvc
def test_the_same_job_gives_the_same_bytes(tmp_path):
    a, _ = _run(SPREAD, tmp_path / "a")
    b, _ = _run(SPREAD, tmp_path / "b")
    for name in ("signals.csv", "plant.csv"):
        assert (a / name).read_bytes() == (b / name).read_bytes()


@needs_msvc
def test_a_pack_that_starts_with_its_fets_off_carries_no_current_in_the_first_tick(tmp_path):
    out = tmp_path / "off"
    out.mkdir()
    job = json.loads((SPREAD / "job.json").read_text(encoding="utf-8-sig"))
    job["pack"]["initial_fets"] = "off"
    (out / "job.json").write_text(json.dumps(job), encoding="utf-8")
    res = run_job_python(out / "job.json", out, in_process=True)
    assert res["engine_status"] == "ok" and res["pack_initial_fets"] == "off"
    rows = (out / "signals.csv").read_text(encoding="ascii").splitlines()
    cols = rows[0].split(",")
    first, second = rows[1].split(","), rows[2].split(",")
    assert float(first[cols.index("pack_current_a")]) == 0.0
    assert float(second[cols.index("pack_current_a")]) > 0.0      # the firmware turned the FETs on in tick 0


@needs_msvc
def test_an_incomplete_heat_model_is_refused_as_the_matlab_engine_refuses_it(tmp_path):
    out = tmp_path / "heat"
    out.mkdir()
    job = json.loads((SPREAD / "job.json").read_text(encoding="utf-8-sig"))
    job["pack"]["thermal"] = {"model": "lumped"}
    (out / "job.json").write_text(json.dumps(job), encoding="utf-8")
    res = run_job_python(out / "job.json", out, in_process=True)
    assert res["engine_status"] == "error" and res["error_class"] == "engine_error"
    assert res["error_reason"] == "pack.thermal needs thermal_mass_j_per_k"


def test_a_missing_source_is_reported_as_such(tmp_path):
    out = tmp_path / "missing"
    out.mkdir()
    job = json.loads((SPREAD / "job.json").read_text(encoding="utf-8-sig"))
    job["dut"]["sources"] = ["dut/no_such_file.c"]
    (out / "job.json").write_text(json.dumps(job), encoding="utf-8")
    res = run_job_python(out / "job.json", out)
    assert res["engine_status"] == "error" and res["error_class"] == "dut_missing_source"
    jsonschema.validate(res, json.loads(SCHEMA.read_text(encoding="utf-8")))


@needs_msvc
def test_the_recorded_run_of_a_pack_that_starts_with_its_fets_off_is_reproduced_with_its_verdict(tmp_path, capsys):
    """MATLAB R2026a ran the job of SPREAD with the pack starting with its FETs off (startup_s 5): no current in the
    first tick, the current the firmware enables from the second. The Python engine gives the inputs and outputs within
    the tolerances, and its logs judged again give the recorded verdict and checks, CHK-STARTUP-CONNECT among them."""
    code = ce.main(["--out", str(tmp_path / "out"), "--fixture", str(FETS_OFF), "--json", str(tmp_path / "rep.json")])
    assert code == 0, capsys.readouterr().out
    rep = json.loads((tmp_path / "rep.json").read_text(encoding="utf-8"))["reports"][0]
    assert rep["signals"]["max_dv"] <= ce.TOL_V and not rep["signals"]["output_ticks"], rep["signals"]
    assert rep["judge"]["same"] == {"verdict": True, "checks": True, "plant_envelope_status": True}, rep["judge"]
    recorded = json.loads((FETS_OFF / "run_record.json").read_text(encoding="utf-8"))["results"]
    assert recorded["verdict"] == "PASS" and "CHK-STARTUP-CONNECT" in [c["check_id"] for c in recorded["checks"]]
    rows = (FETS_OFF / "signals.csv").read_text(encoding="ascii").splitlines()
    cols = rows[0].split(",")
    assert float(rows[1].split(",")[cols.index("pack_current_a")]) == 0.0
    assert float(rows[2].split(",")[cols.index("pack_current_a")]) > 0.0
    res = json.loads((tmp_path / "out" / "result.json").read_text(encoding="utf-8"))
    assert res["pack_initial_fets"] == "off"
