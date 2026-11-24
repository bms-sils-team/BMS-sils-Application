"""Recovery advice end to end: the shipped v2 DUT, the shipped pack model and the Python closed-loop engine.

Two runs per channel. The first one trips a voltage protection under a load, lets the pack rest, and then sends the
current of the other direction through the pack: the protection does not recover, because the requirement set of these
tests puts its recovery level far from the trip level, and the run folder gets its advice. The second one is the same
scenario with a level of the table of that advice (bms_core.recovery.trial_inputs: a copy of the requirement set with
that one level changed, and the DUT configuration with it in its slot). The DUT takes its levels from the DUT
configuration, so the second run recovers, and the pass criterion is that it does so on the predicted tick with the
predicted time of current through the body diode.

The engine builds the DUT with MSVC; without it these tests are skipped, as the other tests of the Python engine.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from bms_core import dut_build as db
from bms_core import recovery
from bms_core.dut_config import derive_dut_config
from bms_core.requirements import load_requirement_set, load_yaml
from bms_core.scenarios import ScenarioSpec
from bms_core.tier_b import run_tier_b

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
SCHEMA = ROOT / "contracts" / "recovery_advice" / "1" / "recovery_advice.schema.json"
DIODE = {"forward_voltage_v": 1.0, "max_power_w": 2.5}
OLD_RECORD_KEYS = {"run_id", "created_utc", "tier", "scenario", "reqset", "dut", "engine", "harness", "results", "artifacts"}
STOP_S = 60.0

pytestmark = pytest.mark.skipif(db.find_vcvars()[0] is None, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


def _json(p: Path):
    return json.loads(Path(p).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def base(tmp_path_factory) -> dict:
    """A plain requirement set for these runs: the shipped one with the recovery level of CUV at 2.95 V and of COV at
    3.95 V, far from the trip levels, and the DUT configuration derived from it."""
    doc = copy.deepcopy(load_yaml(M50T.read_text(encoding="utf-8")))
    doc["reqset"]["id"] = "REQSET-TEST-ADVICE-V0"
    for r in doc["requirements"]:
        if r["id"] == "REQ-CUV-TRIP-01":
            r["recovery"]["condition"]["threshold"]["value"] = 2.95
        if r["id"] == "REQ-COV-TRIP-01":
            r["recovery"]["condition"]["threshold"]["value"] = 3.95
    path = tmp_path_factory.mktemp("advice_set") / "REQSET-TEST-ADVICE-V0.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8", newline="\n")
    rs = load_requirement_set(path)
    return {"path": path, "rs": rs, "params": derive_dut_config(rs, temperature_c=25.0, np_cells=4), "desc": _json(NATIVE)}


def _scenario(sid: str, soc: float, currents: list, verifies: list) -> ScenarioSpec:
    """A 3S4P pack that starts at ``soc``; the first current until 12 s, a rest, the last current from 20 s to the end."""
    return ScenarioSpec.from_dict({
        "id": sid, "title": sid, "tier": "B", "verifies": verifies, "expect": "trip", "version": "1.0.0",
        "pack": {"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": [[soc] * 4] * 3, "temperature_c": 25.0, "body_diode": DIODE},
        "stimulus": {"mode": "plant", "stop_time_s": STOP_S, "request": {"t": [0.0, 12.0, 20.0], "i_a": currents}},
        "segments": [], "faults": [], "generator": {"family": "CL", "variant": "ADVICE", "seed": 0}, "notes": ""})


def _run(spec: ScenarioSpec, rs, params: dict, desc: dict, out: Path) -> tuple:
    rec = run_tier_b(spec, rs, desc, params, out_dir=out, adapter="python", coverage=False)
    assert rec["engine"]["engine_status"] == "ok", rec["engine"].get("error")
    assert set(rec) == OLD_RECORD_KEYS and "recovery_advice" not in json.dumps(rec, default=str)
    doc = recovery.read_advice(out)
    schema = _json(SCHEMA)
    assert doc is not None and [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(doc)] == []
    return rec, doc


def _check(rec: dict, check_id: str) -> dict:
    return next(c for c in rec["results"]["checks"] if c["check_id"] == check_id)


def _first_then_trial(tmp_path: Path, base: dict, spec: ScenarioSpec, req_id: str, fet: str) -> tuple:
    """The first run and its advice, then the same scenario with the level of the table that is nearest to the present
    one (a row of the fixed step): (entry of the first run, the picked row, entry of the second run, its record)."""
    rec, doc = _run(spec, base["rs"], base["params"], base["desc"], tmp_path / "first")
    (e,) = doc["advice"]
    assert e["req_id"] == req_id and not e["recovery"]["recovered"] and not doc["reqset"]["trial"]
    # the diode of the entry, the body diode use of the run and CHK-BODY-DIODE read the same current
    judged = _check(rec, "CHK-BODY-DIODE")["measured"]["by_fet"][fet]
    use = doc["body_diode_use"]["by_fet"][fet]
    for key in ("conducting_s", "peak_current_a", "mean_current_a", "peak_power_w", "over_limit_s"):
        assert e["diode"][key] == judged[key] == use[key], key
    assert e["diode"]["heat_j"] == pytest.approx(use["heat_j"]) and doc["body_diode"]["max_power_w"] == 2.5
    row = next(r for r in e["levels"] if r["reached"] and not r.get("present") and not r.get("highest"))
    trial = recovery.trial_inputs(base["path"], base["params"], req_id, row["level"], tmp_path / "trial", of_run="first")
    rec2, doc2 = _run(spec, load_requirement_set(trial["reqset_path"]), trial["dut_params"], base["desc"], tmp_path / "second")
    assert rec2["reqset"]["id"] == trial["reqset_id"] and doc2["reqset"]["trial"] is True
    assert _json(tmp_path / "second" / "job.json")["dut"]["params"]["thresholds"][trial["slot"]] == row["level"]
    (e2,) = doc2["advice"]
    return e, row, e2, rec2


def test_cuv_under_load_then_a_charge_and_a_level_of_the_table_recovers_as_predicted(tmp_path, base):
    """25 A pull the lowest group of a nearly empty pack to its CUV level; the trip cuts the load, the cell returns
    towards its rest voltage, and 4 A of charge then pass the body diode of the discharge FET."""
    spec = _scenario("SCN-ADVICE-CUV-01", 0.010, [-25.0, 0.0, 4.0], ["REQ-CUV-TRIP-01"])
    e, row, e2, rec2 = _first_then_trial(tmp_path, base, spec, "REQ-CUV-TRIP-01", "discharge")
    assert e["channel"] == "CUV" and e["recovery"]["level"] == 2.95 and e["closest"]["short_by"] > 0.1
    assert e["held_off"] == {"enable": "discharge_enable", "fet": "discharge"} and e["diode"]["direction"] == "charge"
    assert e["diode"]["first_time_s"] == pytest.approx(20.0, abs=0.11) and e["diode"]["mean_current_a"] == pytest.approx(4.0, abs=1e-6)
    assert e["diode"]["over_limit_s"] == e["diode"]["conducting_s"] > 35.0        # 4 W against the declared 2.5 W
    # the other side: the load was cut and the cell came back by itself, short of the levels of the table above it
    assert e["return"]["cut_current_a"] == pytest.approx(-25.0, abs=1e-6) and 2.55 < e["return"]["value"] < row["level"]
    assert not e["return"]["past_the_level"]
    assert 2.5 < row["level"] < 2.95 and row["recovery_tick"] > 200             # reached by the charge, not by the return
    # the second run: it recovers on the predicted tick, with the predicted time and heat of the diode
    assert e2["recovery"]["level"] == row["level"] and e2["recovery"]["recovered"]
    assert e2["recovery"]["tick"] == row["recovery_tick"]
    assert e2["diode"]["conducting_s"] == row["diode"]["conducting_s"] and e2["diode"]["heat_j"] == pytest.approx(row["diode"]["heat_j"])
    assert e2["trip"] == e["trip"] and e2["text"]["title"].startswith("CUV recovered ")
    # after the recovery the run is another run: the discharge FET is back, and the charge no longer passes its diode
    assert _check(rec2, "CHK-BODY-DIODE")["measured"]["by_fet"]["discharge"]["conducting_s"] == e2["diode"]["conducting_s"]


def test_cov_while_charging_then_a_discharge_and_a_level_of_the_table_recovers_as_predicted(tmp_path, base):
    """The mirror: 10 A of charge take the highest group of a nearly full pack to its COV level; 20 A of discharge then
    pass the body diode of the charge FET."""
    spec = _scenario("SCN-ADVICE-COV-01", 0.985, [10.0, 0.0, -20.0], ["REQ-COV-TRIP-01"])
    e, row, e2, rec2 = _first_then_trial(tmp_path, base, spec, "REQ-COV-TRIP-01", "charge")
    assert e["channel"] == "COV" and e["recovery"]["level"] == 3.95 and e["closest"]["short_by"] > 0.0
    assert e["held_off"] == {"enable": "charge_enable", "fet": "charge"} and e["diode"]["direction"] == "discharge"
    assert e["diode"]["mean_current_a"] == pytest.approx(20.0, abs=1e-6) and e["diode"]["peak_power_w"] == pytest.approx(20.0, abs=1e-6)
    assert e["return"]["cut_current_a"] == pytest.approx(10.0, abs=1e-6) and row["level"] < e["return"]["value"] < 4.2
    assert 3.95 < row["level"] < 4.2
    assert e2["recovery"]["level"] == row["level"] and e2["recovery"]["recovered"]
    assert e2["recovery"]["tick"] == row["recovery_tick"]
    assert e2["diode"]["conducting_s"] == row["diode"]["conducting_s"] and e2["diode"]["heat_j"] == pytest.approx(row["diode"]["heat_j"])
    assert e2["text"]["title"].startswith("COV recovered ")
