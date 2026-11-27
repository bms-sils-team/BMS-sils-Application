"""A gauge export for a pack whose parallel count the requirement set does not cover (2026-11-27).

The lead's point: a data flash has no row for the parallel count. A gauge IC knows its cells in series and the
capacity of the pack, and its protection settings are in its export whatever a requirement set covers. Until now a
pack with another Np than the over-current requirements of the set are written for had no DUT configuration at all,
with or without an export, because the export was read against a configuration derived from the whole set.
Expectations:

* ``derive_partial_dut_config`` gives the slots the set states and None for a channel without exactly one applicable
  trip requirement, and names that channel with the sentence ``derive_dut_config`` refuses with; for a pack the set
  covers it is ``derive_dut_config``; ``derive_dut_config`` itself refuses as before;
* ``gauge_settings`` takes such a base: the file fills the slots the set does not state, the result names them
  (``slots_without_base``), and a slot that neither the file nor the set holds is refused with one sentence that names
  it; ``differences`` leaves a slot without a reference out;
* ``capacity_check``: a pack fits its gauge while the capacity of one cell times the parallel count is not above the
  largest Design Capacity of the family, and the Design Capacity of the file is compared with the pack;
* the command ``gauge-config`` writes the configuration for such a pack, says which channels no requirement judges,
  prints the capacity check, and ends with 2 only when a slot has no value at all;
* a closed-loop run of such a pack (2S2P, the shipped gauge example, the Python engine): the gauge trips its
  over-current protection at its own setting, the over-current requirement of the set is not judged (one check
  CHK-APPLICABILITY, INCONCLUSIVE, NOT_APPLICABLE) and nothing of the run is a FAIL because of it.

The closed-loop test builds the shipped example with MSVC x64 and is skipped without it.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from bms_core import dut_build as db
from bms_core import gauge_gg as g
from bms_core.cli import main
from bms_core.dut_config import derive_dut_config, derive_partial_dut_config
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import load_scenario
from bms_core.tier_b import run_tier_b

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "dut" / "data_flash" / "m50t_3s4p_test.gg.csv"
REQSET = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
GAUGE_DUT = ROOT / "dut" / "dut_gauge_host_smbus_example.json"
BASE = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
OVER_CURRENT_SLOTS = ["OCC trip", "OCC recovery", "OCD trip", "OCD recovery", "OCC trip delay", "OCC recovery delay",
                      "OCD trip delay", "OCD recovery delay"]
needs_msvc = pytest.mark.skipif(db.find_vcvars()[0] is None, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(REQSET)


def _text(**changes) -> str:
    """The example file with rows replaced or dropped (None), keyed "Class/Subclass/Parameter"."""
    out = []
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        if line.startswith("*"):
            out.append(line)
            continue
        cls, sub, name, _value, _unit = [f.strip('"') for f in line.split('","')]
        key = f"{cls}/{sub}/{name}"
        if key in changes:
            if changes[key] is None:
                continue
            value, unit = changes[key]
            line = f'"{cls}","{sub}","{name}","{value}","{unit}"'
        out.append(line)
    return "\n".join(out) + "\n"


@pytest.mark.parametrize("np_cells", [1, 2, 3, 8])
def test_the_partial_configuration_names_the_channels_the_set_does_not_cover(rs, np_cells):
    part = derive_partial_dut_config(rs, temperature_c=25.0, np_cells=np_cells)
    assert sorted(part["missing"]) == ["OCC", "OCD"]
    assert part["missing"]["OCC"].startswith("OCC: expected exactly one applicable trip requirement")
    assert part["thresholds"][4:8] == [None] * 4 and part["delays"][4:8] == [None] * 4
    for k in (0, 1, 2, 3, 8, 9, 10, 11):                                   # COV, CUV, OT, UT apply to every Np
        assert part["thresholds"][k] == BASE["thresholds"][k] and part["delays"][k] == BASE["delays"][k]
    assert sorted(part["derived_from"]["requirements"]) == ["COV", "CUV", "OT", "UT"]
    assert part["derived_from"]["np"] == np_cells and part["interface"] == "bms_dut_step_v2/v2"
    with pytest.raises(ValueError, match="OCC: expected exactly one applicable trip requirement"):
        derive_dut_config(rs, temperature_c=25.0, np_cells=np_cells)        # the whole configuration is refused as before


def test_the_partial_configuration_of_a_covered_pack_is_the_whole_one(rs):
    part, whole = derive_partial_dut_config(rs, temperature_c=25.0, np_cells=4), derive_dut_config(rs, temperature_c=25.0, np_cells=4)
    assert part["missing"] == {}
    assert part["thresholds"] == whole["thresholds"] == BASE["thresholds"] and part["delays"] == whole["delays"]
    assert part["derived_from"]["requirements"] == whole["derived_from"]["requirements"]


def test_the_file_fills_the_slots_the_set_does_not_state(rs):
    base = derive_partial_dut_config(rs, temperature_c=25.0, np_cells=2)
    s = g.gauge_settings(g.read_gg(EXAMPLE), ts_s=rs.ts_s, base=base)
    assert s["thresholds"] == BASE["thresholds"] and s["delays"] == BASE["delays"]       # the values of the file
    assert s["slots_without_base"] == OVER_CURRENT_SLOTS
    assert (s["slots_from_file"], s["slots_from_base"]) == (20, 4)
    by_slot = {i["slot"]: i for i in s["items"]}
    assert all(by_slot[slot]["source"] == "data flash" for slot in OVER_CURRENT_SLOTS)
    assert g.differences(s, base) == []                                    # nothing to compare the over-current slots with
    covered = g.gauge_settings(g.read_gg(EXAMPLE), ts_s=rs.ts_s, base=derive_partial_dut_config(rs, temperature_c=25.0, np_cells=4))
    assert covered["slots_without_base"] == [] and covered["thresholds"] == s["thresholds"]


def test_a_slot_that_nobody_holds_is_named(rs, tmp_path):
    lacking = tmp_path / "lacking.gg.csv"
    lacking.write_text(_text(**{"Protections/OCD1/Threshold": None, "Protections/OCD/Recovery Delay": None}), encoding="utf-8")
    gg = g.read_gg(lacking)
    with pytest.raises(g.GaugeFileError) as e:
        g.gauge_settings(gg, ts_s=rs.ts_s, base=derive_partial_dut_config(rs, temperature_c=25.0, np_cells=2))
    said = str(e.value)
    assert "no value for OCD trip (Protections / OCD1 / Threshold); OCD recovery delay (Protections / OCD / Recovery Delay)" in said
    assert "the file has no row for them" in said and "the requirement set states nothing for these slots" in said
    # the same file for a pack the set covers: the slots keep the values of the set, as before
    s = g.gauge_settings(gg, ts_s=rs.ts_s, base=derive_dut_config(rs, temperature_c=25.0, np_cells=4))
    assert s["thresholds"][6] == BASE["thresholds"][6] and s["slots_from_base"] == 6


def test_differences_leave_out_a_slot_without_a_reference(rs, tmp_path):
    changed = tmp_path / "changed.gg.csv"
    changed.write_text(_text(**{"Protections/OCD1/Threshold": ("-13000", "mA"), "Protections/CUV/Threshold": ("2800", "mV")}),
                       encoding="utf-8")
    gg = g.read_gg(changed)
    for np_cells, slots in ((2, ["CUV trip"]), (4, ["CUV trip", "OCD trip"])):
        base = derive_partial_dut_config(rs, temperature_c=25.0, np_cells=np_cells)
        s = g.gauge_settings(gg, ts_s=rs.ts_s, base=base)
        assert s["thresholds"][6] == -13.0
        assert [d["slot"] for d in g.differences(s, base)] == slots


def test_the_capacity_of_the_pack_against_the_gauge():
    gg = g.read_gg(EXAMPLE)                                                 # Design Capacity 19440 mAh
    fits = g.capacity_check(gg, cell_capacity_ah=4.86, np_cells=4)
    assert fits["fits"] and fits["largest_np"] == 6 and fits["limit_mah"] == 32767
    assert fits["pack_capacity_mah"] == pytest.approx(19440.0) and fits["design_capacity_mah"] == 19440.0
    assert abs(fits["differs_pct"]) < 1e-9 and not fits["differs"] and fits["row"]["line"] == 9
    assert fits["sentences"][0] == ("A pack with 4 cells in parallel of 4.86 Ah has 19440 mAh, within the largest Design Capacity of "
                                    "this gauge family (32767 mAh; up to 6 such cells in parallel).")
    assert "Check that the export belongs to this pack" not in fits["sentences"][1]
    two = g.capacity_check(gg, cell_capacity_ah=4.86, np_cells=2)           # the file is the export of a 4P pack
    assert two["fits"] and two["differs"] and two["differs_pct"] == pytest.approx(100.0)
    assert two["sentences"][1].endswith("100.0 % above the capacity of the pack. Check that the export belongs to this pack.")
    assert g.capacity_check(gg, cell_capacity_ah=4.86, np_cells=6)["fits"]
    seven = g.capacity_check(gg, cell_capacity_ah=4.86, np_cells=7)         # 34020 mAh
    assert not seven["fits"] and "the gauge cannot be set to the capacity of this pack (at most 6 such cells in parallel)" in seven["sentences"][0]
    no_row = g.capacity_check(g.parse_gg(_text(**{"Gas Gauging/Design/Design Capacity mAh": None})), cell_capacity_ah=4.86, np_cells=4)
    assert no_row["design_capacity_mah"] is None and no_row["differs_pct"] is None and not no_row["differs"]
    assert no_row["sentences"][1] == "The file has no row Design Capacity mAh."
    for bad in ({"cell_capacity_ah": 0.0, "np_cells": 4}, {"cell_capacity_ah": 4.86, "np_cells": 0},
                {"cell_capacity_ah": float("nan"), "np_cells": 4}):
        with pytest.raises(g.GaugeFileError):
            g.capacity_check(gg, **bad)
    with pytest.raises(g.GaugeFileError, match="the mapping expects mAh"):
        g.capacity_check(g.parse_gg(_text(**{"Gas Gauging/Design/Design Capacity mAh": ("19.44", "Ah")})), cell_capacity_ah=4.86, np_cells=4)


def test_the_command_writes_the_configuration_of_a_pack_the_set_does_not_cover(tmp_path, capsys):
    out = tmp_path / "np2"
    assert main(["gauge-config", str(EXAMPLE), "--reqset", str(REQSET), "--np", "2", "--cell-capacity-ah", "4.86", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "20 of 24 slots from the file, 4 from REQSET-M50T-3S4P-V0" in printed
    assert "every slot that REQSET-M50T-3S4P-V0 states at 25 degC, Np 2 equals the configuration derived from it" in printed
    for channel in ("OCC", "OCD"):
        assert (f"REQSET-M50T-3S4P-V0 has no single {channel} trip requirement at 25 degC, Np 2: the {channel} settings are those "
                "of the file, and no requirement judges that channel at these conditions") in printed
    assert "capacity: A pack with 2 cells in parallel of 4.86 Ah has 9720 mAh, within the largest Design Capacity" in printed
    params = json.loads((out / "dut_params_gauge.json").read_text(encoding="utf-8"))
    assert params["thresholds"] == BASE["thresholds"] and params["delays"] == BASE["delays"]
    record = json.loads((out / "gauge_settings.json").read_text(encoding="utf-8"))
    assert sorted(record["base"]["missing"]) == ["OCC", "OCD"] and record["base"]["thresholds"][4:8] == [None] * 4
    assert record["slots_without_base"] == OVER_CURRENT_SLOTS and record["differences"] == []
    assert record["capacity"]["fits"] is True and record["capacity"]["cell_capacity_ah"] == 4.86
    # without the option the capacity of the cell model the platform ships is taken
    assert main(["gauge-config", str(EXAMPLE), "--reqset", str(REQSET), "--np", "8", "--out", str(tmp_path / "np8")]) == 0
    assert "the gauge cannot be set to the capacity of this pack" in capsys.readouterr().out
    lacking = tmp_path / "lacking.gg.csv"
    lacking.write_text(_text(**{"Protections/OCC1/Threshold": None}), encoding="utf-8")
    assert main(["gauge-config", str(lacking), "--reqset", str(REQSET), "--np", "2", "--out", str(tmp_path / "none")]) == 2
    assert "no value for OCC trip (Protections / OCC1 / Threshold)" in capsys.readouterr().err and not (tmp_path / "none").exists()


@needs_msvc
def test_a_closed_loop_run_of_such_a_pack_is_run_and_its_over_current_is_not_judged(tmp_path, rs):
    """2S2P with the shipped gauge example. The file gives the gauge an over-current level for two cells in parallel
    (-13.1 A after 2 s); a load of 16 A from 3 s opens the discharge FET by that setting. The over-current requirement
    of the set is written for Np 4, so it is not judged here, and nothing of the run fails because of it."""
    export = tmp_path / "np2.gg.csv"
    export.write_text(_text(**{"Protections/OCD1/Threshold": ("-13100", "mA"), "Protections/OCC1/Threshold": ("6110", "mA"),
                               "Gas Gauging/Design/Design Capacity mAh": ("9720", "mAh")}), encoding="utf-8")
    base = derive_partial_dut_config(rs, temperature_c=25.0, np_cells=2)
    settings = g.gauge_settings(g.read_gg(export), ts_s=rs.ts_s, base=base)
    params = g.dut_params(settings)
    assert params["thresholds"][6] == -13.1 and params["delays"][6] == 20
    spec = load_scenario("SCN-GAUGE-NP2-OCD-01", verifies=["REQ-OCD-TRIP-01", "REQ-CUV-TRIP-01"], expect="trip", shape="step",
                         request={"t": [0.0, 3.0], "i_a": [-2.0, -16.0]}, stop_time_s=10.0, title="over-current of a 2P pack")
    spec.pack = {"ns": 2, "np": 2, "cell_stage": "S5", "initial_soc": [[0.6, 0.6], [0.6, 0.6]], "temperature_c": 25.0,
                 "deviation": {"capacity_pct": 0, "r0_pct": 0, "ocv_pct": 0, "rc_pct": 0, "tau_pct": 0}}
    out = tmp_path / "RUN"
    rec = run_tier_b(spec, rs, json.loads(GAUGE_DUT.read_text(encoding="utf-8")), params, out_dir=out, coverage=False,
                     adapter="python")
    rows = list(csv.DictReader(open(out / "signals.csv", newline="", encoding="utf-8")))
    opened = [k for k, r in enumerate(rows) if float(r["t"]) >= 3.0 and float(r["discharge_enable"]) == 0]
    assert opened and rows[opened[0]]["trip_ocd"] == "1"
    assert float(rows[opened[0]]["t"]) == pytest.approx(3.0 + 2.0 - rs.ts_s)     # the 20th tick in a row at the gauge's own level
    checks = rec["results"]["checks"]
    of_ocd = [c for c in checks if c.get("req_id") == "REQ-OCD-TRIP-01"]
    assert [(c["check_id"], c["verdict"], c["reason_code"]) for c in of_ocd] == [("CHK-APPLICABILITY", "INCONCLUSIVE", "NOT_APPLICABLE")]
    assert any(c.get("req_id") == "REQ-CUV-TRIP-01" and c["check_id"] != "CHK-APPLICABILITY" for c in checks)   # CUV applies to any Np
    assert not [c for c in checks if c["verdict"] == "FAIL"], [(c["check_id"], c.get("reason_code")) for c in checks if c["verdict"] == "FAIL"]
    assert rec["results"]["verdict"] != "FAIL"
