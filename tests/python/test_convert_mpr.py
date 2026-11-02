"""tools/convert_mpr.py: row filters on synthetic arrays, path mapping, and one real-file check.

The real-file test converts Expt 4 cell D Set 1 part 1 (Zenodo 10637534) into a temporary
folder; it is skipped when the extracted .mpr or galvani is not available.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[2]


def _load_tool():
    spec = importlib.util.spec_from_file_location("convert_mpr", REPO / "tools" / "convert_mpr.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["convert_mpr"] = mod
    spec.loader.exec_module(mod)
    return mod


cm = _load_tool()

CELL_D_PART1 = (REPO.parent / "data" / "zenodo_10637534" / "Expt 4 - Drive Cycle Aging (Control)" / "Raw Data"
                / "Degradation Cycling" / "Set 1" / "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell D_CE1.mpr")


def _arrays(n=10):
    t = np.arange(n, dtype=float)
    v = np.full(n, 3.7)
    i = np.full(n, -1.0)
    ns = np.zeros(n, dtype=int)
    return t, v, i, ns


def test_step_blocks():
    s, e = cm.step_blocks(np.array([0, 0, 1, 1, 1, 5, 0]))
    assert s.tolist() == [0, 2, 5, 6]
    assert e.tolist() == [2, 5, 6, 7]
    s, e = cm.step_blocks(np.array([], dtype=int))
    assert s.size == 0 and e.size == 0


def test_clean_data_keeps_everything():
    t, v, i, ns = _arrays()
    keep, reason, t_r = cm.filter_rows(t, v, i, ns)
    assert keep.all() and set(reason) == {""} and np.array_equal(t_r, t)


def test_v_out_of_range_drops_lead_fault_readings():
    t, v, i, ns = _arrays(20)
    v[18] = -0.16212186          # the two Expt 4 glitch levels
    v[19] = 10.16132
    keep, reason, _ = cm.filter_rows(t, v, i, ns)
    assert reason[18] == reason[19] == "v_out_of_range"
    assert keep[:18].all() and not keep[18:].any()


def test_window_bounds_are_inclusive_and_configurable():
    t, v, i, ns = _arrays(4)
    ns[:] = [0, 1, 2, 3]                # one row per step, so the fault_step rule stays out of it
    v[:] = [2.0, 4.4, 1.999, 4.401]
    keep, reason, _ = cm.filter_rows(t, v, i, ns)
    assert keep.tolist() == [True, True, False, False]
    keep, _, _ = cm.filter_rows(t, v, i, ns, v_min=2.5, v_max=4.25)
    assert keep.tolist() == [False, False, False, False]


def test_fault_step_drops_in_range_rows_of_a_mostly_faulty_block():
    t, v, i, ns = _arrays(16)
    ns[:] = [6] * 10 + [11] * 6
    v[9] = -0.16                                  # end of a good block: only this row goes
    v[10:16] = [-0.16, 4.39, 10.16, -0.16, 3.1, -0.16]   # block 11: 4 of 6 bad -> all dropped
    keep, reason, _ = cm.filter_rows(t, v, i, ns)
    assert keep[:9].all() and reason[9] == "v_out_of_range"
    assert list(reason[10:]) == ["v_out_of_range", "fault_step", "v_out_of_range", "v_out_of_range",
                                 "fault_step", "v_out_of_range"]
    assert not keep[10:].any()


def test_fault_fraction_threshold():
    t, v, i, ns = _arrays(4)
    v[:2] = 10.16                                   # exactly half the block bad
    keep, reason, _ = cm.filter_rows(t, v, i, ns, fault_fraction=0.5)
    assert not keep.any() and list(reason[2:]) == ["fault_step", "fault_step"]
    keep, reason, _ = cm.filter_rows(t, v, i, ns, fault_fraction=0.51)
    assert keep.tolist() == [False, False, True, True]


def test_nan_rule_takes_precedence():
    t, v, i, ns = _arrays(5)
    v[1] = np.nan
    i[2] = np.nan
    t[3] = np.nan
    keep, reason, _ = cm.filter_rows(t, v, i, ns)
    assert list(reason) == ["", "nan", "nan", "nan", ""]
    assert keep.tolist() == [True, False, False, False, True]


def test_time_not_increasing_after_rounding():
    t = np.array([0.0, 1.0, 1.0, 2.0, 1.5, 3.0, 3.00001, 4.0])
    v = np.full(t.size, 3.7)
    i = np.zeros(t.size)
    ns = np.zeros(t.size, dtype=int)
    keep, reason, t_r = cm.filter_rows(t, v, i, ns)
    # repeated stamp, backward jump, and a stamp equal to its predecessor at 0.1 ms resolution
    assert np.flatnonzero(~keep).tolist() == [2, 4, 6]
    assert set(reason[~keep]) == {"time_not_increasing"}
    assert np.all(np.diff(t_r[keep]) > 0)


def test_time_rule_ignores_rows_dropped_earlier():
    # a glitch row with a far-future stamp must not make later good rows look non-increasing
    t = np.array([0.0, 1.0, 1e9, 2.0, 3.0])
    v = np.array([3.7, 3.7, 10.16, 3.7, 3.7])
    keep, reason, _ = cm.filter_rows(t, v, np.zeros(5), np.zeros(5, dtype=int))
    assert keep.tolist() == [True, True, False, True, True]


def test_length_mismatch_raises():
    with pytest.raises(ValueError):
        cm.filter_rows(np.arange(3.0), np.ones(2), np.ones(3), np.zeros(3))


def test_describe_drops_reports_blocks_and_positions():
    t, v, i, ns = _arrays(16)
    ns[:] = [6] * 10 + [11] * 6
    v[9] = -0.16
    v[10:16] = [-0.16, 4.39, 10.16, -0.16, 3.1, -0.16]
    _, reason, _ = cm.filter_rows(t, v, i, ns)
    w = cm.describe_drops(reason, "v_out_of_range", t, ns)
    assert w["n_dropped"] == 5 and w["n_blocks"] == 2
    assert w["by_ns"] == {"6": 1, "11": 4}
    assert w["position"] == {"block_end": 1, "inside_block": 1}
    assert w["blocks"][0]["first_row"] == 9 and w["blocks"][0]["ns"] == 6
    f = cm.describe_drops(reason, "fault_step", t, ns)
    assert f["n_dropped"] == 2 and f["by_ns"] == {"11": 2}
    empty = cm.describe_drops(reason, "nan", t, ns)
    assert empty["n_dropped"] == 0 and empty["blocks"] == [] and empty["blocks_truncated"] is False


def test_dropped_spans_largest_first():
    keep = np.array([True, False, True, False, False, False, True])
    t = np.arange(7.0)
    ns = np.array([0, 0, 1, 1, 2, 2, 2])
    spans = cm.dropped_spans(keep, t, ns)
    assert [(s["first_row"], s["n_rows"]) for s in spans] == [(3, 3), (1, 1)]
    assert spans[0]["ns_values"] == [1, 2] and spans[0]["kept_before_row"] == 2
    assert cm.dropped_spans(np.ones(3, dtype=bool), t[:3], ns[:3]) == []


def test_sign_check():
    t = np.arange(200.0)
    ns = np.r_[np.zeros(100, dtype=int), np.ones(100, dtype=int)]
    v = np.r_[np.linspace(4.0, 3.8, 100), np.linspace(3.8, 4.1, 100)]
    i = np.r_[np.full(100, -5.0), np.full(100, 1.5)]
    ok = cm.sign_check(t, i, v, ns)
    assert ok["ok"] and ok["discharge_steps"] == 1 and ok["charge_steps"] == 1
    bad = cm.sign_check(t, -i, v, ns)              # flipped current convention
    assert not bad["ok"]


def test_derived_paths(tmp_path):
    root = tmp_path / "data"
    src = root / "zenodo_1" / "Expt X" / "Raw" / "a b.mpr"
    src.parent.mkdir(parents=True)
    src.write_bytes(b"x")
    csv, js = cm.derived_paths(src, root)
    assert csv == (root / "zenodo_1" / "derived" / "Expt X" / "Raw" / "a b.csv").resolve()
    assert js == csv.with_suffix(".json")
    with pytest.raises(ValueError):
        cm.derived_paths(tmp_path / "elsewhere.mpr", root)
    inside = root / "zenodo_1" / "derived" / "x.mpr"
    inside.parent.mkdir(parents=True)
    inside.write_bytes(b"x")
    with pytest.raises(ValueError):
        cm.derived_paths(inside, root)


@pytest.mark.skipif(not CELL_D_PART1.is_file(), reason="Expt 4 cell D Set 1 part 1 .mpr not extracted")
def test_real_cell_d_part1(tmp_path):
    pytest.importorskip("galvani")
    out_csv = tmp_path / "cellD_part1.csv"
    out_json = tmp_path / "cellD_part1.json"
    side = cm.convert(CELL_D_PART1, out_csv, out_json, log=lambda *_: None)
    assert side["rows_total"] == 391770 and side["rows_kept"] == 107261
    drops = {r["rule"]: r["n_dropped"] for r in side["rules"]}
    assert drops == {"nan": 0, "v_out_of_range": 238148, "fault_step": 46361, "time_not_increasing": 0}
    # the lead fault starts at the end of the 4th drive-cycle step (Ns 6) and runs to the file end
    span = side["dropped_spans"][0]
    assert span["first_row"] == 107261 and span["last_row"] == 391769 and span["ns_values"] == [5, 6, 8, 11]
    assert side["sign_check"]["ok"] and side["start_datetime"] == "2020-07-23T13:33:22"
    assert len(side["source_sha256"]) == 64 and side["galvani_version"] != "unknown"
    assert json.loads(out_json.read_text(encoding="utf-8"))["rows_kept"] == 107261
    with open(out_csv, encoding="utf-8") as f:
        assert f.readline().strip() == ",".join(cm.COLUMNS)
    m = np.loadtxt(out_csv, delimiter=",", skiprows=1)
    assert m.shape == (107261, 8)
    t, i_a, v = m[:, 0], m[:, 1], m[:, 2]
    assert np.all(np.diff(t) > 0)
    assert 2.45 < v.min() and v.max() < 4.25
    assert -6.42 < i_a.min() < -6.40 and 2.33 < i_a.max() < 2.35
    # rested full state before the first drive-cycle discharge (Ns 4), then the 5 A step (Ns 5)
    k = np.flatnonzero(m[:, 4] == 5)[0]
    assert abs(t[k] - 24407.5) < 0.1 and abs(v[k - 1] - 4.181) < 0.002 and i_a[k] < -4.9
    # discharge lowers the voltage over the 5 A step
    k_end = k + np.flatnonzero(m[k:, 4] != 5)[0] - 1
    assert v[k_end] < v[k]
    # a second call is a no-op (same source hash and converter version)
    again = cm.convert(CELL_D_PART1, out_csv, out_json, log=lambda *_: None)
    assert again["created_utc"] == side["created_utc"]
