"""The heat model and the runs in pieces of the Python closed-loop engine (bms_core/pyengine)."""

import json
import shutil
import sys
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core.pyengine.adapter import run_job_python
from bms_core.pyengine.thermal import HeatError, HeatModel

ROOT = Path(__file__).resolve().parents[2]
REFS = ROOT / "tests" / "fixtures" / "pyengine_refs"
HEAT_REF = REFS / "heat_network_500s"
LUMPED_REF = REFS / "heat_lumped_500s"
SPREAD =ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "suite1" / "runs" / "RUN-20261110-0002"
SCHEMA = json.loads((ROOT / "contracts" / "result_json" / "1" / "result.schema.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(ROOT / "tools" / "regression"))
import compare_engines as ce  # noqa: E402

HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


def _job(src: Path, out: Path, **changes) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    job = json.loads((src / "job.json").read_text(encoding="utf-8-sig"))
    for key, value in changes.items():
        node = job
        *path, last = key.split(".")
        for p in path:
            node = node[p]
        node[last] = value
    (out / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return out / "job.json"


@needs_msvc
def test_the_recorded_heat_network_run_is_reproduced(tmp_path):
    """500 s of a MATLAB run (network of 29 paths, two sensor cells, the air from 60 to 30 degC at 420 s, OT trip at
    291.7 s): the firmware's inputs and outputs and the cell temperatures within the tolerances."""
    out = tmp_path / "heat"
    out.mkdir()
    shutil.copyfile(HEAT_REF / "job.json", out / "job.json")
    res = run_job_python(out / "job.json", out, in_process=True)
    assert res["engine_status"] == "ok", res.get("error_reason")
    job = json.loads((HEAT_REF / "job.json").read_text(encoding="utf-8-sig"))
    sig = ce.compare_signals(HEAT_REF, out, [float(x) for x in job["dut"]["params"]["thresholds"]], tol_t=ce.TOL_T)
    assert sig["ok"] and not sig["output_ticks"] and sig["max_dt"] <= 1e-3, sig
    plant = ce.compare_plant(HEAT_REF, out)
    assert plant["ok"] and plant["common_rows"] == 501 and plant["max_dt_cell"] <= 1e-3, plant
    assert res["pack_thermal"]["model"] == "network" and res["pack_thermal"]["temperature_source"] == "sensor"
    assert res["kernel"]["heat_losses"].startswith("i^2 R0 + v1^2/R1 + v2^2/R2")
    jsonschema.validate(res, SCHEMA)


def test_the_sensor_temperature_is_the_hottest_above_the_split_else_the_coldest():
    th = {"model": "lumped", "thermal_mass_j_per_k": 70.0, "r_ambient_k_per_w": 15.0, "r_intercell_k_per_w": 5.0,
          "temperature_source": "sensor", "temperature_cells": [[1, 1], [2, 2]], "temperature_split_c": 17.5}
    hm = HeatModel(th, 2, 2, 25.0)
    hm.temp_k = np.array([30.0, 99.0, -99.0, 20.0]) + 273.15          # cells 1-2 and 2-1 carry no sensor
    assert hm.dut_temperature_c(0.0) == pytest.approx(30.0)
    hm.temp_k = np.array([5.0, 99.0, -99.0, 10.0]) + 273.15
    assert hm.dut_temperature_c(0.0) == pytest.approx(5.0)
    hm2 = HeatModel({**th, "temperature_source": "pack_max"}, 2, 2, 25.0)
    hm2.temp_k = hm.temp_k.copy()
    assert hm2.dut_temperature_c(0.0) == pytest.approx(99.0)


def test_the_air_profile_is_linear_and_held_after_its_last_point():
    th = {"model": "network", "thermal_mass_j_per_k": 70.0, "r_ambient_k_per_w": 15.0,
          "ambient_profile": {"t": [0.0, 10.0], "c": [60.0, 40.0]}}
    hm = HeatModel(th, 1, 2, 25.0)
    assert hm.air_c(0.0) == 60.0 and hm.air_c(5.0) == pytest.approx(50.0) and hm.air_c(99.0) == 40.0
    assert hm.ambient_c == 60.0


def test_a_cell_relaxes_to_the_air_with_its_time_constant():
    hm = HeatModel({"model": "lumped", "thermal_mass_j_per_k": 70.0, "r_ambient_k_per_w": 10.0,
                    "r_intercell_k_per_w": 5.0, "ambient_c": 25.0, "initial_temperature_c": 45.0}, 1, 1, 25.0)
    for _ in range(14000):                                               # 700 s = one time constant (70 J/K x 10 K/W)
        hm.advance(np.zeros((1, 1)), 0.05, 0.0)
    assert hm.cells_c()[0] == pytest.approx(25.0 + 20.0 * np.exp(-1.0), abs=1e-6)


def test_heat_settings_the_matlab_engine_refuses_are_refused():
    with pytest.raises(HeatError):
        HeatModel({"model": "lumped", "thermal_mass_j_per_k": 70.0}, 1, 1, 25.0)       # no r_ambient_k_per_w
    with pytest.raises(HeatError):
        HeatModel({"model": "warm", "thermal_mass_j_per_k": 70.0, "r_ambient_k_per_w": 1}, 1, 1, 25.0)
    with pytest.raises(HeatError):
        HeatModel({"model": "network", "thermal_mass_j_per_k": 70.0, "r_ambient_k_per_w": 1.0,
                   "temperature_source": "sensor"}, 2, 2, 25.0)


def test_paths_of_a_pack_with_one_cell_per_group_are_left_out_with_a_warning():
    hm = HeatModel({"model": "lumped", "thermal_mass_j_per_k": 70.0, "r_ambient_k_per_w": 15.0,
                    "r_intercell_k_per_w": 5.0, "intergroup_paths": [[1, 1, 1]]}, 2, 1, 25.0)
    assert hm.intergroup_count == 0 and hm.warnings and "one cell per group" in hm.warnings[0]


@needs_msvc
def test_a_lumped_heat_run_heats_the_cells_and_writes_the_heat_columns(tmp_path):
    job = _job(SPREAD, tmp_path / "lumped", **{"pack.thermal": {
        "model": "lumped", "thermal_mass_j_per_k": 70.0, "r_ambient_k_per_w": 15.0, "r_intercell_k_per_w": 5.0,
        "intergroup_paths": [[1, 1, 1], [2, 4, 4]], "temperature_source": "pack_max"}})
    res = run_job_python(job, job.parent, in_process=True)
    assert res["engine_status"] == "ok", res.get("error_reason")
    head = (job.parent / "plant.csv").read_text(encoding="ascii").splitlines()[0].split(",")
    assert head[-1] == "temp_amb_c" and "temp_cell_3_4_c" in head
    assert res["pack_thermal"]["intergroup_paths"] == 2 and res["pack_library"].startswith("bms_pyengine_thermal_pack_")
    assert res["pack_thermal"]["cell_temperature_max_c"] > 25.0                 # charging heats the cells
    jsonschema.validate(res, SCHEMA)


@needs_msvc
def test_a_run_in_pieces_ends_at_the_stop_request_as_a_run_with_that_stop_time(tmp_path):
    live = tmp_path / "live"
    job = _job(SPREAD, live)
    (live / "stop.request").write_text("5", encoding="ascii")
    res = run_job_python(job, live, in_process=True, live={"chunk_s": 2.0, "pace": 0})
    # live_options clears an old stop request before the run, so write it again and run once more
    assert res["engine_status"] == "ok"
    (live / "stop.request").write_text("5", encoding="ascii")
    from bms_core.pyengine.adapter import dut_dll_for_job
    from bms_core.pyengine.loop import run_job_file
    dll, _ = dut_dll_for_job(json.loads(job.read_text(encoding="utf-8")))
    res = run_job_file(job, live, dll, live={"chunk_s": 2.0, "pace": 0})
    assert res["live"]["stopped_on_request"] and res["stop_time_s"] == pytest.approx(6.0)
    assert res["live"]["stop_time_requested_s"] == 12.0 and res["live"]["chunk_s"] == pytest.approx(2.0)
    jsonschema.validate(res, SCHEMA)
    one = _job(SPREAD, tmp_path / "one", **{"stimulus.stop_time_s": 6.0})
    run_job_python(one, one.parent, in_process=True)
    for name in ("signals.csv", "plant.csv"):
        assert (live / name).read_bytes() == (one.parent / name).read_bytes(), name
    head = (live / "live.csv").read_text(encoding="ascii").splitlines()[0]
    assert head.startswith("t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,charge_enable")
    assert head.endswith("i_pack_a,i_cmd_a")


@needs_msvc
def test_the_recorded_lumped_heat_run_is_reproduced_with_its_verdict(tmp_path, capsys):
    """500 s that MATLAB R2026a recorded with the heat model "lumped" (the numbers of the layout options square, 2 mm,
    forced cooling: eight paths between the groups; the sensor cells 2-2 and 1-1, the air from 60 to 30 degC at 421 s,
    24 A discharge, OT trip at 365.2 s): the firmware's inputs and outputs and the cell temperatures within the
    tolerances, and the Python logs judged again give the recorded verdict and checks."""
    code = ce.main(["--out", str(tmp_path / "out"), "--fixture", str(LUMPED_REF), "--json", str(tmp_path / "rep.json")])
    assert code == 0, capsys.readouterr().out
    rep = json.loads((tmp_path / "rep.json").read_text(encoding="utf-8"))["reports"][0]
    assert not rep["signals"]["output_ticks"] and rep["signals"]["max_dt"] <= ce.TOL_T, rep["signals"]
    assert rep["plant"]["common_rows"] == 501 and rep["plant"]["max_dt_cell"] <= ce.TOL_T, rep["plant"]
    assert rep["judge"]["same"] == {"verdict": True, "checks": True, "plant_envelope_status": True}, rep["judge"]
    res = json.loads((tmp_path / "out" / "result.json").read_text(encoding="utf-8"))
    assert res["pack_thermal"]["model"] == "lumped" and res["pack_thermal"]["intergroup_paths"] == 8
    jsonschema.validate(res, SCHEMA)
