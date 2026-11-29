"""The cell tables and the pack solver of the Python closed-loop engine (bms_core/pyengine)."""

import json
from pathlib import Path

import numpy as np
import pytest

from bms_core.pyengine.cells import R_NEGLIGIBLE_OHM, TAU_NEGLIGIBLE_S, CellError, load_cell, s0_tables
from bms_core.pyengine.grid import colon, hold_profile
from bms_core.pyengine.pack import Pack, PackError, job_matrix

ROOT = Path(__file__).resolve().parents[2]
PLANT = ROOT / "engine" / "plant"
REFS = ROOT / "tests" / "fixtures" / "pyengine_refs"


@pytest.mark.parametrize("stage", ["S1", "S2", "S3", "S4", "S5", "S6", "S7"])
def test_a_stage_file_is_read_as_the_matlab_plant_gets_it(stage):
    cell = load_cell(stage)
    d = json.loads((PLANT / f"m50t_{stage.lower()}.json").read_text(encoding="utf-8"))
    assert cell.capacity_ah == d["capacity_ah"]
    assert np.array_equal(cell.soc_bp, np.asarray(d["soc_bp"], float))
    assert np.array_equal(cell.ocv_v, np.asarray(d["ocv_v"], float))
    n_rc = int(d.get("n_rc") or 0)
    assert cell.n_rc == n_rc
    col = cell.column(298.15)
    assert col.shape == (len(d["soc_bp"]), 8)
    if n_rc >= 1:
        assert np.array_equal(col[:, 2], np.asarray(d["r_rc_ohm"], float)[0])
    else:
        assert np.all(col[:, 2] == R_NEGLIGIBLE_OHM) and np.all(col[:, 3] == TAU_NEGLIGIBLE_S)
    if n_rc < 2:
        assert np.all(col[:, 4] == R_NEGLIGIBLE_OHM) and np.all(col[:, 5] == TAU_NEGLIGIBLE_S)
    facts = cell.result_facts()
    assert facts["cell_source"] == f"file:{PLANT / f'm50t_{stage.lower()}.json'}"
    assert len(facts["cell_file_sha256"]) == 64


def test_s0_is_the_datasheet_baseline_with_no_validity_envelope():
    cell = load_cell("S0")
    assert cell.capacity_ah == 5.0 and cell.n_rc == 0 and cell.validity == {}
    assert np.allclose(cell.column(298.15)[:, 0], 2.5 + 1.7 * np.array([0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0]))
    assert s0_tables().hyst_model == "none"


def test_a_missing_stage_is_refused():
    with pytest.raises(CellError):
        load_cell("S9")


def test_job_matrix_follows_matlab_reshape():
    assert np.array_equal(job_matrix(0.5, 2, 3, "x"), np.full((2, 3), 0.5))
    nested = [[1, 2, 3], [4, 5, 6]]
    assert np.array_equal(job_matrix(nested, 2, 3, "x"), np.asarray(nested, float))
    # a flat list fills column by column, as MATLAB reshape(v, ns, np)
    assert np.array_equal(job_matrix([1, 2, 3, 4, 5, 6], 2, 3, "x"), np.array([[1, 3, 5], [2, 4, 6]], float))
    with pytest.raises(PackError):
        job_matrix([1, 2, 3], 2, 3, "x")


def test_the_tick_grid_is_matlab_colon_bit_for_bit():
    ref = json.loads((REFS / "RUN-20261110-0020.json").read_text(encoding="utf-8"))
    job = json.loads((ROOT / "tests/fixtures/closed_loop_baseline/suite2/runs/RUN-20261110-0020/job.json")
                     .read_text(encoding="utf-8-sig"))
    g = colon(0.0, job["stimulus"]["ts_s"], job["stimulus"]["stop_time_s"])
    assert np.array_equal(g, np.asarray(ref["tgrid"], float))


def test_hold_profile_is_a_zero_order_hold():
    g = colon(0.0, 0.1, 1.0)
    y = hold_profile([0.2, 0.5], [3.0, 7.0], g)
    assert list(y[:2]) == [3.0, 3.0] and y[2] == 3.0 and y[4] == 3.0 and y[5] == 7.0 and y[-1] == 7.0


def test_cells_of_a_group_share_one_voltage_and_the_current():
    cell = load_cell("S5")
    dev = {"capacity_pct": np.array([[1.0, -1.0]]), "r0_pct": np.array([[2.0, -2.0]])}
    p = Pack(cell, 1, 2, soc0=np.array([[0.6, 0.4]]), hyst0=np.zeros((1, 2)), deviation=dev, temperature_k=298.15)
    v, ic, _ = p.group_out(4.0)
    assert ic.sum() == pytest.approx(4.0, abs=1e-12)
    p.advance(4.0, 1.0)
    v2, ic2, s2 = p.group_out(0.0)
    assert ic2.sum() == pytest.approx(0.0, abs=1e-12)
    assert ic2[0, 0] < 0 < ic2[0, 1]          # at rest the fuller cell charges the emptier one
    assert s2[0, 0] > s2[0, 1]


def test_a_nonzero_instantaneous_hysteresis_is_refused():
    cell = load_cell("S6")
    cell.hyst_inst_v = np.full_like(cell.hyst_inst_v, 0.01)
    with pytest.raises(PackError):
        Pack(cell, 1, 1, soc0=np.full((1, 1), 0.5), hyst0=np.zeros((1, 1)), deviation={}, temperature_k=298.15)
