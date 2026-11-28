"""The Python closed-loop engine on packs of 1, 2 and 4 cells in series with 4 in parallel, against the MATLAB runs
recorded for it: the generated closed-loop scenarios of each shape (tests/fixtures/pyengine_refs/shapes_4p) and one run
of each with the heat model (shapes_4p_heat). The pack of 3 in series is the closed-loop baseline."""

import json
import shutil
import sys
from pathlib import Path

import pytest

from bms_core import dut_build as db

ROOT = Path(__file__).resolve().parents[2]
SHAPES = ROOT / "tests" / "fixtures" / "pyengine_refs" / "shapes_4p"
HEAT = ROOT / "tests" / "fixtures" / "pyengine_refs" / "shapes_4p_heat"
sys.path.insert(0, str(ROOT / "tools" / "regression"))
import compare_engines as ce  # noqa: E402

HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")

#: series cells of each recorded shape
SERIES = {"1s4p": 1, "2s4p": 2, "4s4p": 4}
#: the closed-loop scenarios that generate-b makes from REQSET-M50T-3S4P-V0 for a pack of 4 cells in parallel, each with
#: the verdict MATLAB recorded on every one of the three shapes (the three INCONCLUSIVE ones are made to be so)
RECORDED = {
    "SCN-CL-COV-CHARGE-01": "PASS",
    "SCN-CL-COV-NSNP-SPREAD-01": "PASS",
    "SCN-CL-COV-SAFE-01": "INCONCLUSIVE",
    "SCN-CL-CUV-DISCHARGE-01": "PASS",
    "SCN-CL-CUV-SAFE-01": "INCONCLUSIVE",
    "SCN-CL-OCC-STEP-01": "PASS",
    "SCN-CL-OCC-VALIDITY-DEMO-01": "INCONCLUSIVE",
    "SCN-CL-OCD-STEP-01": "PASS",
    "SCN-CL-OCD-VALIDITY-INSIDE-01": "PASS",
    "SCN-CL-OT-RAMP-01": "PASS",
    "SCN-CL-UT-RAMP-01": "PASS",
}


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


@pytest.mark.parametrize("shape", sorted(SERIES))
def test_the_fixture_holds_every_generated_scenario_of_the_shape_as_matlab_recorded_it(shape):
    folders = sorted(p for p in (SHAPES / shape).iterdir() if p.is_dir())
    assert [p.name for p in folders] == sorted(RECORDED)
    for folder in folders:
        pack = _json(folder / "job.json")["pack"]
        assert (pack["ns"], pack["np"], pack["cell_stage"]) == (SERIES[shape], 4, "S5"), folder
        record = _json(folder / "run_record.json")
        assert record["scenario"]["id"] == folder.name and record["results"]["verdict"] == RECORDED[folder.name], folder
        engine = record["engine"]
        assert engine["engine_status"] == "ok" and engine["env"]["matlab_release"] == "2026a", folder
        head = (folder / "plant.csv").read_text(encoding="ascii").splitlines()[0].split(",")
        assert [c for c in head if c.startswith("v_group_")] == [f"v_group_{k + 1}" for k in range(SERIES[shape])], folder


@needs_msvc
@pytest.mark.parametrize("shape", sorted(SERIES))
def test_the_python_engine_gives_the_matlab_runs_of_the_shape_with_their_verdicts(shape, tmp_path, capsys):
    """Every recorded job of the shape, run again with the Python engine: the inputs of the firmware and the plant rows
    within the tolerances of the tool (1 mV, 1e-6 A), the outputs of the firmware equal on every tick, and the logs
    judged again give the recorded verdict, checks and plant envelope."""
    code = ce.main(["--out", str(tmp_path / "out"), "--fixture", str(SHAPES / shape), "--json", str(tmp_path / "rep.json")])
    assert code == 0, capsys.readouterr().out
    reports = _json(tmp_path / "rep.json")["reports"]
    assert len(reports) == len(RECORDED)
    for rep in reports:
        signals, plant = rep["signals"], rep["plant"]
        assert signals["max_dv"] <= ce.TOL_V and signals["max_di"] <= ce.TOL_I and not signals["output_ticks"], rep["run"]
        assert plant["ok"] and plant["max_dv"] <= ce.TOL_V and plant["max_di"] <= ce.TOL_I, rep["run"]
        assert rep["judge"]["same"] == {"verdict": True, "checks": True, "plant_envelope_status": True}, rep["run"]
        assert rep["judge"]["recorded_verdict"] == RECORDED[Path(rep["run"]).name], rep["run"]


#: heat paths between the series groups of each shape in the layout "square" (four cells of a row above four of the next)
HEAT_PATHS = {"1s4p": 0, "2s4p": 4, "4s4p": 12}


@needs_msvc
@pytest.mark.parametrize("shape", sorted(SERIES))
def test_the_python_engine_gives_the_matlab_run_of_the_shape_with_the_heat_model(shape, tmp_path, capsys):
    """One run per shape that MATLAB R2026a recorded with the heat model "lumped" (layout options square, 2 mm, forced
    cooling): every cell starts at 50 degC in air of 85 degC, 24 A discharge, two sensor cells, until the
    over-temperature trip and the end at 150 s. The cells of a pack do not warm alike there (a cell at a corner takes
    more heat from the air than one inside), so a heat path between the wrong cells would show: the cell temperatures
    and the temperature the firmware gets within the tolerance, the outputs of the firmware equal on every tick, and
    the logs judged again give the recorded verdict and checks. A pack of one series group has no path between groups."""
    (ref,) = [p for p in (HEAT / shape).iterdir() if p.is_dir()]
    job = _json(ref / "job.json")
    thermal = job["pack"]["thermal"]
    assert (job["pack"]["ns"], job["pack"]["np"]) == (SERIES[shape], 4) and thermal["model"] == "lumped", ref
    assert len(thermal["intergroup_paths"]) == HEAT_PATHS[shape], ref
    recorded = _json(ref / "run_record.json")
    assert recorded["engine"]["env"]["matlab_release"] == "2026a", ref
    rows = (ref / "signals.csv").read_text(encoding="ascii").splitlines()
    j = rows[0].split(",").index("trip_ot")
    assert rows[1].split(",")[j] == "0" and rows[-1].split(",")[j] == "1", ref      # the recorded run trips on over-temperature
    plant = (ref / "plant.csv").read_text(encoding="ascii").splitlines()            # its rows at whole seconds
    cells = [float(v) for name, v in zip(plant[0].split(","), plant[-1].split(",")) if name.startswith("temp_cell_")]
    assert len(cells) == 4 * SERIES[shape] and max(cells) - min(cells) > 1.0, ref   # and its cells differ by more than 1 K

    code = ce.main(["--out", str(tmp_path / "out"), "--fixture", str(HEAT / shape), "--json", str(tmp_path / "rep.json")])
    assert code == 0, capsys.readouterr().out
    (rep,) = _json(tmp_path / "rep.json")["reports"]
    assert not rep["signals"]["output_ticks"] and rep["signals"]["max_dt"] <= ce.TOL_T, rep["signals"]
    assert rep["plant"]["common_rows"] == 151 and rep["plant"]["max_dt_cell"] <= ce.TOL_T, rep["plant"]
    assert rep["judge"]["same"] == {"verdict": True, "checks": True, "plant_envelope_status": True}, rep["judge"]
    res = _json(tmp_path / "out" / ref.name / "result.json")
    assert res["pack_thermal"]["model"] == "lumped" and res["pack_thermal"]["intergroup_paths"] == HEAT_PATHS[shape]


@needs_msvc
def test_a_changed_voltage_of_the_last_group_of_the_largest_pack_is_caught(tmp_path):
    """The comparison reads every group of the pack: 2 mV more on the fourth group in the plant log of a 4S4P reference
    is a difference, and the same reference as it was recorded is none."""
    ref = tmp_path / "fixture" / "SCN-CL-CUV-DISCHARGE-01"
    shutil.copytree(SHAPES / "4s4p" / "SCN-CL-CUV-DISCHARGE-01", ref)
    assert ce.main(["--out", str(tmp_path / "out"), "--fixture", str(tmp_path / "fixture")]) == 0
    raw = (ref / "plant.csv").read_bytes()
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    lines = raw.split(newline)
    j = lines[0].split(b",").index(b"v_group_4")
    for n in range(1, len(lines)):
        if lines[n]:
            row = lines[n].split(b",")
            row[j] = repr(float(row[j]) + 0.002).encode("ascii")
            lines[n] = b",".join(row)
    (ref / "plant.csv").write_bytes(newline.join(lines))
    assert ce.main(["--out", str(tmp_path / "out"), "--fixture", str(tmp_path / "fixture")]) == 1
