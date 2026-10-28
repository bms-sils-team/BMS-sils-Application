"""Scenario specs: symbolic resolution in float32, fault realisation, round-trip, hashing."""

from __future__ import annotations

import numpy as np
import pytest

from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import Fault, ScenarioSpec, Segment, realise_tier_a, resolve_value
from bms_core.harness_a.dll_runner import DEFAULT_DLL

ROOT = DEFAULT_DLL.parents[2]


@pytest.fixture(scope="module")
def cov_req():
    rs = load_requirement_set(ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml")
    return oracle_view(rs.by_id("REQ-COV-TRIP-01-ILL"))


@pytest.fixture(scope="module")
def ocd_req():
    rs = load_requirement_set(ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml")
    return oracle_view(rs.by_id("REQ-OCD-TRIP-01-ILL"))


def test_symbolic_threshold_steps_are_one_float32_ulp(cov_req):
    thr = resolve_value("thr", "max_group_voltage_v", cov_req)
    up = resolve_value("thr+1ulp", "max_group_voltage_v", cov_req)
    down = resolve_value("thr-1ulp", "max_group_voltage_v", cov_req)
    assert thr == float(np.float32(4.20))
    assert np.float32(up) == np.nextafter(np.float32(thr), np.float32(np.inf))
    assert np.float32(down) == np.nextafter(np.float32(thr), np.float32(-np.inf))
    assert down < thr < up


def test_symbolic_direction_follows_operator_for_low_limit_channels(ocd_req):
    """For OCD (<=), 'thr+1ulp' must step MORE negative (further into tripping)."""
    thr = resolve_value("thr", "pack_current_a", ocd_req)
    into = resolve_value("thr+1ulp", "pack_current_a", ocd_req)
    out = resolve_value("thr-1ulp", "pack_current_a", ocd_req)
    assert into < thr < out
    rec = resolve_value("rec", "pack_current_a", ocd_req)
    rec_into = resolve_value("rec+1ulp", "pack_current_a", ocd_req)   # recovery op is >=  -> step up
    assert rec_into > rec


def test_realise_faults(cov_req):
    spec = ScenarioSpec(id="SCN-T-01", tier="A", verifies=["REQ-COV-TRIP-01-ILL"], expect="no_trip",
                        segments=[Segment(ticks=20, values={"max_group_voltage_v": 3.70})],
                        faults=[Fault("offset", "max_group_voltage_v", 5, 10, value=0.05),
                                Fault("frozen", "max_group_voltage_v", 12, 15),
                                Fault("dropout_nan", "pack_current_a", 16, 17),
                                Fault("quantize", "min_group_voltage_v", 0, 20, value=0.5)])
    arr = realise_tier_a(spec, {"REQ-COV-TRIP-01-ILL": cov_req})
    assert arr.shape == (20, 4)
    assert np.allclose(arr[5:10, 0], 3.75) and np.allclose(arr[:5, 0], 3.70)
    assert np.allclose(arr[12:15, 0], arr[11, 0])
    assert np.isnan(arr[16, 2]) and not np.isnan(arr[15, 2]) and not np.isnan(arr[17, 2])
    assert np.allclose(arr[:, 1], 3.5)        # 3.70 quantised to 0.5 steps


def test_round_trip_and_hash(tmp_path):
    spec = ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-TIM-INTERRUPT-01.yaml")
    assert spec.id == "SCN-COV-TIM-INTERRUPT-01" and spec.tier == "A"
    out = tmp_path / "copy.json"
    spec.save(out)
    again = ScenarioSpec.load(out)
    assert again.to_dict() == spec.to_dict() and again.sha256() == spec.sha256()


def test_example_scenario_tick_plan(cov_req):
    spec = ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-TIM-INTERRUPT-01.yaml")
    arr = realise_tier_a(spec, {"REQ-COV-TRIP-01-ILL": cov_req})
    assert len(arr) == 10 + 49 + 1 + 60 + 40
    thr32 = np.float32(4.20)
    assert np.all(np.float32(arr[10:59, 0]) > thr32)        # thr+1ulp
    assert np.float32(arr[59, 0]) < thr32                   # the interrupting tick
    assert np.all(np.float32(arr[60:120, 0]) == thr32)      # exactly at threshold (inclusive)
