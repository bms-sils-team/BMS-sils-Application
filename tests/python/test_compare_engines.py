"""tools/regression/compare_engines.py: the Python engine against recorded MATLAB runs, by tolerance."""

import shutil
import sys
from pathlib import Path

import pytest

from bms_core import dut_build as db

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "closed_loop_baseline"
sys.path.insert(0, str(ROOT / "tools" / "regression"))
import compare_engines as ce  # noqa: E402

HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


@needs_msvc
def test_two_recorded_runs_are_within_the_tolerances(tmp_path, capsys):
    code = ce.main(["--out", str(tmp_path / "out"), "--only", "RUN-20261110-0006", "RUN-20261110-0021",
                    "--json", str(tmp_path / "rep.json")])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "2 / 2 runs within the tolerances" in out


@needs_msvc
def test_a_changed_output_in_the_reference_is_caught(tmp_path):
    ref = tmp_path / "fixture" / "suite1" / "runs" / "RUN-20261110-0006"
    shutil.copytree(FIXTURE / "suite1" / "runs" / "RUN-20261110-0006", ref)
    lines = (ref / "signals.csv").read_bytes().split(b"\r\n")
    head = lines[0].split(b",")
    j = head.index(b"charge_enable")
    row = lines[5].split(b",")
    row[j] = b"0" if row[j] == b"1" else b"1"
    lines[5] = b",".join(row)
    (ref / "signals.csv").write_bytes(b"\r\n".join(lines))
    code = ce.main(["--out", str(tmp_path / "out"), "--fixture", str(tmp_path / "fixture")])
    assert code == 1


def test_the_signal_comparison_lists_a_tick_near_a_threshold_as_an_exception(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    head = ("t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,status,trip_cov,trip_cuv,trip_occ,"
            "trip_ocd,trip_ot,trip_ut,charge_enable,discharge_enable,fault_mask,count_cov,count_cuv,count_occ,count_ocd,"
            "count_ot,count_ut")
    row = "0,{v},3.6,1,25,0,0,0,0,0,0,0,1,1,0,{c},0,0,0,0,0"
    (a / "signals.csv").write_bytes((head + "\r\n" + row.format(v="4.19999", c=0) + "\r\n").encode("ascii"))
    (b / "signals.csv").write_bytes((head + "\r\n" + row.format(v="4.20001", c=1) + "\r\n").encode("ascii"))
    rep = ce.compare_signals(a, b, [4.2])
    assert rep["output_ticks"] == [0] and rep["exceptions"] and not rep["unexplained_output_ticks"]


LIVE_HEAD = ("t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,charge_enable,discharge_enable,"
             "fault_mask,v_group_1,i_pack_a,i_cmd_a")


def _live(folder: Path, rows: list) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "live.csv").write_bytes(("\n".join([LIVE_HEAD] + rows) + "\n").encode("ascii"))
    return folder


def test_the_live_comparison_takes_the_tolerances_and_catches_a_changed_enable(tmp_path):
    ref = _live(tmp_path / "ref", ["0,4.1,4,-24,25,1,1,0,4.1,-24,-24", "0.1,4.1,4,-24,25,1,1,0,4.1,-24,-24"])
    near = _live(tmp_path / "near", ["0,4.1000002,4,-24,25,1,1,0,4.1000002,-24,-24", "0.1,4.1,4,-24,25,1,1,0,4.1,-24,-24"])
    off = _live(tmp_path / "off", ["0,4.1,4,-24,25,1,1,0,4.1,-24,-24", "0.1,4.1,4,-24,25,1,0,2,4.1,-24,-24"])
    warm = _live(tmp_path / "warm", ["0,4.1,4,-24,25.05,1,1,0,4.1,-24,-24", "0.1,4.1,4,-24,25,1,1,0,4.1,-24,-24"])
    assert ce.compare_live(ref, near)["ok"]
    rep = ce.compare_live(ref, off)
    assert not rep["ok"] and rep["state_rows"] == [1]
    assert ce.compare_live(ref, off, allowed_ticks={1})["ok"]          # a tick compare_signals explained
    assert not ce.compare_live(ref, warm)["ok"]                        # no heat model: the temperature is equal
    assert ce.compare_live(ref, warm, tol_t=ce.TOL_T)["ok"]
