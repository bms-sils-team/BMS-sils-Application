"""tools/module_check/platform_deviation.py: the deviations with which the platform's pack stands for the cells of a
module. Made-up numbers only (engine/plant/m50t_s5.json is the one file of the repository used); no measured record is
read here."""

import json
import os
import subprocess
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
import platform_deviation as dv  # noqa: E402


def stage_file(folder: Path) -> Path:
    """A made-up cell file of the plant's form: 5 Ah, R0 falling from 40 to 20 mOhm over the SOC."""
    d = {"capacity_ah": 5.0, "soc_bp": [0.0, 0.5, 1.0], "temp_bp_k": [298.15], "ocv_v": [3.0, 3.6, 4.2],
         "r0_ohm": [0.040, 0.030, 0.020], "n_rc": 0}
    path = Path(folder) / "stage.json"
    path.write_text(json.dumps(d), encoding="utf-8")
    return path


def summary_of(cells: dict) -> dict:
    """A summary of the cell identification with the keys the tool reads."""
    return {"cells": [{"cell": name, "capacity_ah": cap, "r0_points": {"soc": soc, "r0_ohm": r0}}
                      for name, (cap, soc, r0) in cells.items()]}


def test_the_two_rules_on_numbers_done_by_hand(tmp_path):
    stage = load_cell("stage", stage_file(tmp_path))
    # the stage has 35 mOhm at SOC 0.25, 25 mOhm at 0.75 and holds 20 mOhm beyond SOC 1
    one = dv.deviation_of(stage, 4.9, [0.25, 0.75, 1.2], [0.035 * 1.10, 0.025 * 0.90, 0.020 * 1.03])
    assert one["capacity_pct"] == pytest.approx(-2.0, abs=1e-12)          # 4.9 / 5.0 - 1
    assert one["r0_pct"] == pytest.approx(1.0, abs=1e-10)                # mean(1.10, 0.90, 1.03) - 1
    assert one["n_r0_points"] == 3
    assert one["r0_ratio_min"] == pytest.approx(0.90) and one["r0_ratio_max"] == pytest.approx(1.10)
    # the mean of the ratios, not the ratio of the means: one point at a low SOC must not weigh more
    assert one["r0_pct"] != pytest.approx(100.0 * (np.mean([0.0385, 0.0225, 0.0206]) / np.mean([0.035, 0.025, 0.020]) - 1.0),
                                          abs=1e-3)


def test_a_cell_that_is_the_stage_has_no_deviation():
    stage = load_cell("S5", S5)
    soc = np.linspace(0.05, 0.95, 9)
    r0 = np.interp(soc, stage.soc_bp, np.asarray(stage.column(298.15))[:, dv.R0_COLUMN])
    one = dv.deviation_of(stage, float(stage.capacity_ah), soc, r0)
    assert abs(one["capacity_pct"]) < 1e-12 and abs(one["r0_pct"]) < 1e-12


def test_cells_come_out_in_the_order_asked_for(tmp_path):
    stage = load_cell("stage", stage_file(tmp_path))
    summary = summary_of({"A": (5.05, [0.5], [0.033]), "B": (4.95, [0.5], [0.027]), "C": (5.0, [0.5], [0.030])})
    dev, detail = dv.deviations(summary, stage, ["C", "A", "B"])
    assert sorted(dev) == ["capacity_pct", "r0_pct"]
    assert dev["capacity_pct"] == pytest.approx([0.0, 1.0, -1.0], abs=1e-10)
    assert dev["r0_pct"] == pytest.approx([0.0, 10.0, -10.0], abs=1e-10)
    assert [row["cell"] for row in detail] == ["C", "A", "B"]
    # the same cell twice is two positions with the same values
    dev2, _ = dv.deviations(summary, stage, ["A", "A"])
    assert dev2["capacity_pct"][0] == dev2["capacity_pct"][1] and dev2["r0_pct"][0] == dev2["r0_pct"][1]


@pytest.mark.parametrize("cap, soc, r0, text", [
    (5.0, [], [], "at least one R0 point"),
    (5.0, [0.5, 0.6], [0.03], "at least one R0 point"),
    (5.0, [0.5], [0.0], "finite and positive"),
    (5.0, [0.5], [float("nan")], "finite and positive"),
    (0.0, [0.5], [0.03], "positive number"),
])
def test_values_it_cannot_use_are_refused(tmp_path, cap, soc, r0, text):
    stage = load_cell("stage", stage_file(tmp_path))
    with pytest.raises(dv.DeviationError, match=text):
        dv.deviation_of(stage, cap, soc, r0)


def test_a_cell_the_summary_does_not_hold_is_named(tmp_path):
    stage = load_cell("stage", stage_file(tmp_path))
    summary = summary_of({"A": (5.0, [0.5], [0.03])})
    with pytest.raises(dv.DeviationError, match="no cell Z .*holds A"):
        dv.deviations(summary, stage, ["A", "Z"])
    with pytest.raises(dv.DeviationError, match="cell A: the summary lacks"):
        dv.deviations({"cells": [{"cell": "A", "capacity_ah": 5.0}]}, stage, ["A"])


def _run(args, cwd=ROOT):
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, "-P", str(TOOLS / "platform_deviation.py"), *map(str, args)], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)


def test_command_line_writes_a_file_the_check_reads(tmp_path):
    stage = stage_file(tmp_path)
    summary = tmp_path / "summary.json"
    summary.write_text(json.dumps(summary_of({"A": (5.05, [0.25, 0.75], [0.0385, 0.0225]), "B": (4.9, [0.5], [0.030])})),
                       encoding="utf-8")
    out = tmp_path / "sub" / "dev.json"
    r = _run(["--summary", summary, "--stage", stage, "--cells", "B", "A", "--out", out])
    assert r.returncode == 0, r.stderr
    dev = json.loads(out.read_text(encoding="utf-8"))
    assert sorted(dev) == ["capacity_pct", "r0_pct"]                     # nothing the reader of the check refuses
    assert dev["capacity_pct"] == pytest.approx([-2.0, 1.0], abs=1e-10)
    assert dev["r0_pct"] == pytest.approx([0.0, 0.0], abs=1e-10)          # A: mean(1.10, 0.90) - 1
    read = gm.cell_deviation(dev, 2)                                     # the reader of run_check
    assert read["capacity_pct"] == pytest.approx([-2.0, 1.0], abs=1e-10) and not np.any(read["ocv_pct"])
    assert "B " in r.stdout and "+1.000 %" in r.stdout
    first = out.read_bytes()
    assert _run(["--summary", summary, "--stage", stage, "--cells", "B", "A", "--out", out]).returncode == 0
    assert out.read_bytes() == first                                     # the same inputs, the same bytes


def test_command_line_says_what_it_cannot_use(tmp_path):
    stage = stage_file(tmp_path)
    r = _run(["--summary", tmp_path / "none.json", "--stage", stage, "--cells", "A", "--out", tmp_path / "d.json"])
    assert r.returncode == 2 and "summary" in r.stderr and not (tmp_path / "d.json").exists()
    summary = tmp_path / "summary.json"
    summary.write_text(json.dumps(summary_of({"A": (5.0, [0.5], [0.03])})), encoding="utf-8")
    r = _run(["--summary", summary, "--stage", stage, "--cells", "Q", "--out", tmp_path / "d.json"])
    assert r.returncode == 2 and "no cell Q" in r.stderr and not (tmp_path / "d.json").exists()
