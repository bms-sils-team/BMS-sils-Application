"""tools/module_check/run_check.py, the resistance between the module terminals and the first position
(--terminal-mohm). Made-up cells and a synthetic record only; no measured record is read here."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from bms_core.pyengine.cells import load_cell

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools" / "module_check"
S5 = ROOT / "engine" / "plant" / "m50t_s5.json"
sys.path.insert(0, str(TOOLS))
import group_model as gm  # noqa: E402
import run_check as rc  # noqa: E402

R_TERMINAL_MOHM = 5.0
HEAD = ["Test_Times", "Step_Index", "VoltageV", "CurrentA", "CurrentA_Cell_1", "CurrentA_Cell_2"]


def cell_file(folder: Path, name: str, capacity_ah: float, r0: float, shift_v: float) -> Path:
    """A made-up cell of the plant's form: a straight OCV, one R0, one RC pair."""
    d = {"capacity_ah": capacity_ah, "soc_bp": [0.0, 0.5, 1.0], "temp_bp_k": [298.15],
         "ocv_v": [3.0 + shift_v, 3.6 + shift_v, 4.2 + shift_v], "r0_ohm": [r0, r0, r0], "n_rc": 1,
         "r_rc_ohm": [[0.004, 0.004, 0.004]], "tau_rc_s": [[20.0, 20.0, 20.0]]}
    path = Path(folder) / f"{name}.json"
    path.write_text(json.dumps(d), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def made_up(tmp_path_factory):
    """Two different cells in parallel behind a terminal resistance: a rest (step 4), a discharge of 8 A (step 5) and
    a rest (step 6), one row per second. The 'measured' voltage is the voltage at the terminals, so it holds the drop
    over the terminal resistance; the branch currents are the true ones and CurrentA is their sum."""
    folder = tmp_path_factory.mktemp("terminal")
    cells = [cell_file(folder, "a", 5.0, 0.020, 0.0), cell_file(folder, "b", 4.8, 0.026, 0.004)]
    tables = [load_cell(p.stem, p) for p in cells]
    step = np.array([4] * 60 + [5] * 300 + [6] * 90)
    t = np.arange(step.size, dtype=float)
    cur = np.where(step == 5, -8.0, 0.0)
    v_rest = 4.0
    group = gm.ParallelGroup(tables, soc0=gm.initial_soc(tables, v_rest), dt_max=0.05)
    sim = gm.simulate(group, t, cur)
    v_meas = sim.v_term_v + 1e-3 * R_TERMINAL_MOHM * cur
    rows = [",".join(HEAD)]
    for k in range(t.size):
        rows.append(",".join(repr(float(x)) for x in (t[k], step[k], v_meas[k], cur[k], *sim.i_cell_a[k])))
    record = folder / "record.csv"
    record.write_text("\n".join(rows) + "\n", encoding="utf-8")
    criteria = folder / "criteria.json"
    criteria.write_text(json.dumps({"limits": {"judged.voltage.all.rmse_mv": {"max": 1.0}}}), encoding="utf-8")
    return {"folder": folder, "cells": cells, "record": record, "criteria": criteria, "cur": cur, "step": step}


def run(made_up, **kw):
    return rc.run_check(made_up["record"], made_up["criteria"], cells=[str(p) for p in made_up["cells"]], dt_max=0.05, **kw)


def test_the_terminal_resistance_moves_the_terminal_voltage_and_nothing_else(made_up):
    plain = run(made_up)
    with_r = run(made_up, terminal_mohm=R_TERMINAL_MOHM)
    span = slice(59, 450)                                     # the start row (the last row of step 4) to the end
    cur = made_up["cur"][span]
    # the voltage at the terminals is the one of the group plus R times the input current, row by row
    assert np.max(np.abs(with_r.simulation.v_term_v - (plain.simulation.v_term_v + 1e-3 * R_TERMINAL_MOHM * cur))) < 1e-15
    # no cell current, cell voltage or SOC changes
    assert np.array_equal(with_r.simulation.i_cell_a, plain.simulation.i_cell_a)
    assert np.array_equal(with_r.simulation.v_cell_v, plain.simulation.v_cell_v)
    assert np.array_equal(with_r.simulation.soc, plain.simulation.soc)
    assert with_r.report["metrics"]["start"]["soc"] == plain.report["metrics"]["start"]["soc"]
    assert with_r.report["metrics"]["judged"]["currents"] == plain.report["metrics"]["judged"]["currents"]
    assert with_r.report["inputs"]["terminal_mohm"] == R_TERMINAL_MOHM and plain.report["inputs"]["terminal_mohm"] == 0.0


def test_a_record_behind_a_terminal_resistance_is_met_only_with_it(made_up):
    plain = run(made_up)
    with_r = run(made_up, terminal_mohm=R_TERMINAL_MOHM)
    v0, v1 = plain.report["metrics"]["judged"]["voltage"]["all"], with_r.report["metrics"]["judged"]["voltage"]["all"]
    # without it the model is too high by R * |I| = 5 mOhm * 8 A = 40 mV over the whole discharge
    assert v0["mean_mv"] == pytest.approx(40.0, abs=1e-6) and v0["rmse_mv"] == pytest.approx(40.0, abs=1e-6)
    assert v1["rmse_mv"] < 1e-9 and v1["max_abs_mv"] < 1e-9
    assert plain.report["verdicts"]["judged.voltage.all.rmse_mv"]["verdict"] == "outside"
    assert with_r.report["verdicts"]["judged.voltage.all.rmse_mv"]["verdict"] == "within"
    # the rest after the discharge carries no current: the resistance changes nothing there
    assert with_r.report["metrics"]["rest_after"]["voltage"] == plain.report["metrics"]["rest_after"]["voltage"]


def test_the_command_line_takes_it_and_names_it(made_up, tmp_path, capsys):
    out = tmp_path / "out"
    code = rc.main(["--record", str(made_up["record"]), "--cells", *map(str, made_up["cells"]), "--criteria",
                    str(made_up["criteria"]), "--out", str(out), "--dt-max", "0.05", "--terminal-mohm", "5"])
    printed = capsys.readouterr().out
    assert code == 0 and "terminal 5 mOhm" in printed
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["inputs"]["terminal_mohm"] == 5.0 and report["summary"]["within"] == 1


def test_it_is_refused_where_it_cannot_be(made_up, tmp_path, capsys):
    with pytest.raises(rc.CheckError, match="zero or positive"):
        run(made_up, terminal_mohm=-1.0)
    with pytest.raises(rc.CheckError, match="zero or positive"):
        run(made_up, terminal_mohm=float("nan"))
    # the platform's pack has no such resistance
    code = rc.main(["--record", str(made_up["record"]), "--platform-stage", str(S5), "--criteria",
                    str(made_up["criteria"]), "--out", str(tmp_path / "no"), "--terminal-mohm", "2"])
    assert code == 2 and "no resistance at its terminals" in capsys.readouterr().err
    assert not (tmp_path / "no").exists()
