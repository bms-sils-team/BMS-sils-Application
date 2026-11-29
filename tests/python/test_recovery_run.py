"""The recovery advice of a run folder, its readers and the trial of another level (bms_core/recovery.py).

What these tests hold:

* the document of a made run folder follows contracts/recovery_advice/1 and comes back as it was written; a run in
  which nothing tripped and no current passed a body diode has no document and no file;
* a run with diode current and no declaration gives the line with the right times and what to do; with a declaration
  the line carries power, heat and the time above the limit, and its numbers are those of CHK-BODY-DIODE;
* what cannot be worked out is said in the file, and the run keeps its record;
* an older run folder (no file) is read from its logs without anything being written;
* a judged closed-loop run gets the file and its record keeps every key it had (run_tier_b with the recorded engine
  result of SCN-COV-CL-301), and run-b prints the lines;
* the report shows a section only for a run that has the file, and a report without it is the report of the template
  without that section, byte for byte;
* a trial copy of a requirement set differs in the one recovery level, the DUT configuration gets that level in its
  slot, no file handed in is changed, and what cannot be tried is refused with a sentence.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

import jsonschema
import numpy as np
import pytest
import yaml

from bms_core import recovery
from bms_core.dut_config import derive_dut_config
from bms_core.oracle.body_diode import body_diode_check, body_diode_limit
from bms_core.oracle.checks import CHANNELS, SignalLog
from bms_core.requirements import load_requirement_set, load_yaml, oracle_view
from bms_core.scenarios import ScenarioSpec
from test_recovery_advice import DIODE, TS, _cuv_then_charge, _dut, _inputs, _two_stretches
from test_tier_b_optional_entries import NATIVE, PARAMS, SCENARIO, fake_engine  # noqa: F401  (a fixture)

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SAFETY = ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml"
SCHEMA = ROOT / "contracts" / "recovery_advice" / "1" / "recovery_advice.schema.json"
OLD_RECORD_KEYS = {"run_id", "created_utc", "tier", "scenario", "reqset", "dut", "engine", "harness", "results", "artifacts"}
OLD_RESULTS_KEYS = {"verdict", "basis", "checks", "plant_envelope", "designed_outcome_met", "applicability"}


def _json(p: Path):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _errors(doc) -> list:
    schema = _json(SCHEMA)
    return [f"{'/'.join(str(x) for x in e.absolute_path)}: {e.message[:140]}" for e in jsonschema.Draft202012Validator(schema).iter_errors(doc)]


@pytest.fixture(scope="module")
def short_set(tmp_path_factory) -> Path:
    """The shipped set with a CUV and a COV that qualify in three ticks and recover in four: short times for made logs."""
    doc = copy.deepcopy(load_yaml(M50T.read_text(encoding="utf-8")))
    doc["reqset"]["id"] = "REQSET-TEST-SHORT-V0"
    for r in doc["requirements"]:
        if r["id"] in ("REQ-CUV-TRIP-01", "REQ-COV-TRIP-01"):
            r["qualification"] = {"time_s": 0.3, "ticks": 3, "basis": "assumed"}
            r["recovery"].update(time_s=0.4, ticks=4)
    out = tmp_path_factory.mktemp("sets") / "REQSET-TEST-SHORT-V0.yaml"
    out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8", newline="\n")
    return out


def _write_run(run_dir: Path, log: SignalLog, current, *, rs_path: Path, verifies, body_diode=None, tier: str = "B",
               scenario_id: str = "SCN-MADE-01") -> Path:
    """A run folder with the logs of ``log`` (signals.csv, plant.csv with ``current`` held over each tick), its job and a
    run record that names the requirement set."""
    run_dir.mkdir(parents=True)
    n = len(log.t)
    with open(run_dir / "signals.csv", "w", encoding="utf-8", newline="") as fh:
        fh.write("t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,status,"
                 + ",".join(f"trip_{c.lower()}" for c in CHANNELS) + ",charge_enable,discharge_enable,fault_mask\r\n")
        for k in range(n):
            fh.write(",".join([f"{log.t[k]:.15g}", *(f"{log.signals[s][k]:.15g}" for s in
                                                      ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c")),
                               str(int(log.status[k])), *(str(int(log.tripped[c][k])) for c in CHANNELS),
                               str(int(log.charge_enable[k])), str(int(log.discharge_enable[k])), str(int(log.fault_mask[k]))]) + "\r\n")
    with open(run_dir / "plant.csv", "w", encoding="utf-8", newline="") as fh:
        fh.write("t,v_group_1,i_pack_a,i_cmd_a\r\n")
        for k in range(2 * n - 1):
            fh.write(f"{k * TS / 2:.15g},3.6,{float(current[k // 2]):.15g},{float(current[k // 2]):.15g}\r\n")
    pack = {"ns": 1, "np": 4, "cell_stage": "S5", "initial_soc": [[0.5] * 4], "temperature_c": 25.0}
    if body_diode:
        pack["body_diode"] = dict(body_diode)
    rs = load_requirement_set(rs_path)
    (run_dir / "job.json").write_text(json.dumps({"id": "JOB-MADE", "pack": pack}), encoding="utf-8")
    rec = {"run_id": run_dir.name, "created_utc": "2026-11-24T00:00:00+00:00", "tier": tier,
           "scenario": {"id": scenario_id, "verifies": list(verifies), "expect": "trip", "faults": [], "pack": pack, "stimulus": {}},
           "reqset": {"id": rs.id, "version": rs.version, "sha256": rs.sha256, "path": str(rs_path)},
           "dut": {"entry": "bms_dut_step_v2", "sources": ["dut/x.c"], "sources_sha256": "ab" * 32},
           "engine": {"engine_status": "ok", "cell_stage": "S5", "ticks": n}, "harness": {"ts_s": TS},
           "results": {"verdict": "PASS", "basis": ["assumed"], "checks": []}}
    (run_dir / "run_record.json").write_text(json.dumps(rec), encoding="utf-8")
    return run_dir


def _cuv_run(tmp_path: Path, short_set: Path, name: str = "RUN-CUV", *, end_v: float = 2.66, body_diode=DIODE) -> Path:
    rs = load_requirement_set(short_set)
    vmin, current = _cuv_then_charge(end_v=end_v)
    log = _dut(_inputs(len(vmin), vmin=vmin, current=current), [oracle_view(rs.by_id("REQ-CUV-TRIP-01"))])
    return _write_run(tmp_path / name, log, current, rs_path=short_set, verifies=["REQ-CUV-TRIP-01"], body_diode=body_diode)


# ----------------------------------------------------------------------------- the document of a run folder
def test_the_document_of_a_run_folder_follows_its_contract_and_comes_back_as_written(tmp_path, short_set):
    run = _cuv_run(tmp_path, short_set)
    rs = load_requirement_set(short_set)
    doc = recovery.advice_document(["REQ-CUV-TRIP-01", "REQ-NOT-IN-THE-SET", "REQ-FET-LOGIC-01"], rs, run,
                                   diode=body_diode_limit(DIODE), scenario_id="SCN-MADE-01")
    assert _errors(doc) == []
    assert doc["schema"] == recovery.SCHEMA == "bms-sils/recovery-advice/1" and doc["run_id"] == "RUN-CUV"
    assert doc["reqset"] == {"id": "REQSET-TEST-SHORT-V0", "version": rs.version, "sha256": rs.sha256, "trial": False}
    assert doc["body_diode"] == {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}
    assert "not a verdict" in doc["what_it_is"]
    (e,) = doc["advice"]
    assert e["req_id"] == "REQ-CUV-TRIP-01" and e["trip"]["tick"] == 7 and not e["recovery"]["recovered"]
    assert e["text"]["title"] == "CUV did not recover in this run"
    assert e["text"]["figures"] == [{"name": "recovery level", "value": "2.700 V"},
                                    {"name": "highest lowest-cell voltage after the trip", "value": "2.660 V"},
                                    {"name": "short of the recovery level by", "value": "0.040 V"}]
    assert e["text"]["diode"] == [
        "While CUV was tripped the discharge FET was off, and 4.00 A of charge current passed its body diode for 6 s "
        "(from 2 s to 7.9 s).",
        "With the declared diode (1 V forward voltage, limit 2.5 W) that is 4.0 W at most and 24 J of heat, above the limit "
        "for 6 s (CHK-BODY-DIODE of this run judges the limit)."]
    assert e["table"][0] == {"recovery level": "2.700 V (now)", "reached in this run": "not reached",
                             "current through the body diode": "at least 6 s", "heat in the diode": "at least 24 J"}
    assert e["table"][1:] and all(row["reached in this run"].endswith(" s") for row in e["table"][1:])
    assert doc["body_diode_use"]["by_fet"]["discharge"]["conducting_s"] == 6.0
    # written and read
    assert recovery.read_advice(run) is None
    assert recovery.write_advice(run, doc) == recovery.FILE_NAME == "recovery_advice.json"
    raw = (run / "recovery_advice.json").read_bytes()
    assert b"\r" not in raw and recovery.read_advice(run) == doc and recovery.entry_of(doc, "REQ-CUV-TRIP-01") is e
    assert recovery.entry_of(doc, "REQ-COV-TRIP-01") is None and recovery.entry_of(None, "REQ-CUV-TRIP-01") is None
    (run / "recovery_advice.json").write_text('{"schema": "something else"}', encoding="utf-8")
    assert recovery.read_advice(run) is None                  # another document is not read as this one


def test_a_run_in_which_nothing_tripped_and_no_diode_carried_current_has_no_file(tmp_path, short_set):
    rs = load_requirement_set(short_set)
    n = 40
    quiet = _dut(_inputs(n, current=np.full(n, -3.0)), [oracle_view(rs.by_id("REQ-CUV-TRIP-01"))])
    run = _write_run(tmp_path / "RUN-QUIET", quiet, np.full(n, -3.0), rs_path=short_set, verifies=["REQ-CUV-TRIP-01"])
    assert recovery.advice_document(["REQ-CUV-TRIP-01"], rs, run) is None
    assert recovery.run_advice(["REQ-CUV-TRIP-01"], rs, run) is None and not (run / "recovery_advice.json").exists()
    assert recovery.advice_lines(None) == [] and recovery.advice_of_folder(run) is None


def test_diode_current_without_a_trip_and_without_a_declaration_gives_the_line(tmp_path, short_set):
    """The run the lead saw: a discharge passed the body diode of the charge FET in two stretches, the scenario
    declares no diode, so CHK-BODY-DIODE did not run. The run now says it, and what to do to have it judged."""
    rs = load_requirement_set(short_set)
    log, current = _two_stretches()
    run = _write_run(tmp_path / "RUN-DIODE", log, current, rs_path=short_set, verifies=["REQ-CUV-TRIP-01"])
    assert recovery.run_advice(["REQ-CUV-TRIP-01"], rs, run, scenario_id="SCN-MADE-01") == "recovery_advice.json"
    doc = recovery.read_advice(run)
    assert _errors(doc) == [] and doc["advice"] == [] and doc["body_diode"] is None
    (line,) = recovery.advice_lines(doc)
    assert line.startswith("  body diode of the charge FET: 49.6 s in all, 24.8 s without a break, up to 10.00 A (")
    assert "the longest stretch began at 6 s" in line and "a discharge current while the charge FET was off" in line
    assert line.endswith("The run declares no body diode, so its heat is not known and nothing judges it: declare the diode on "
                         "the run page of the app (pack.body_diode of a scenario file) to see its heat and have it judged.")
    assert doc["body_diode_use"]["text"] == [line.strip()] and line.isascii()


def test_with_a_declaration_the_line_carries_what_the_check_measures(tmp_path, short_set):
    rs = load_requirement_set(short_set)
    log, current = _two_stretches()
    declared = {"forward_voltage_v": 0.8, "max_power_w": 6.0, "for_s": 1.0}
    run = _write_run(tmp_path / "RUN-DIODE-DECLARED", log, current, rs_path=short_set, verifies=["REQ-CUV-TRIP-01"],
                     body_diode=declared)
    limit = body_diode_limit(declared)
    doc = recovery.advice_document(["REQ-CUV-TRIP-01"], rs, run, diode=limit)
    assert _errors(doc) == []
    from bms_core.oracle.physical import load_plant_csv
    judged = body_diode_check(SignalLog.from_csv(run / "signals.csv", rs.ts_s), load_plant_csv(run / "plant.csv"), limit, "REQ-A")
    seen, mine = judged.measured["by_fet"]["charge"], doc["body_diode_use"]["by_fet"]["charge"]
    for key in ("conducting_s", "longest_stretch_s", "peak_current_a", "peak_power_w", "peak_tick", "mean_current_a", "over_limit_s"):
        assert mine[key] == seen[key], key
    (line,) = doc["body_diode_use"]["text"]
    assert line.startswith("body diode of the charge FET: 49.6 s in all, 24.8 s without a break, up to 10.00 A (")
    assert (f"With the declared diode (0.8 V forward voltage, limit 6 W): up to 8.0 W, {mine['heat_j']:.0f} J of heat, above "
            f"the limit for {seen['over_limit_s']:g} s (CHK-BODY-DIODE of this run judges the limit).") in line
    assert "declare the diode" not in line


def _braking_load(n: int = 80) -> tuple:
    """A load that draws 6 A and returns 4 A in turn, 2 s each, on a DUT that has its charge FET off from tick 30:
    the log, the current of the plant (a refused charge does not flow) and the schedule of the request."""
    request = np.where((np.arange(n) // 20) % 2 == 0, -6.0, 4.0)
    charge = np.ones(n)
    charge[30:] = 0
    current = request.copy()
    current[31:][(request[31:] > 0)] = 0.0                     # the enable of tick 30 holds from tick 31 on
    log = replace(_inputs(n, current=current), charge_enable=charge.astype(int))
    return log, current, [{"from_s": 2.0 * k, "a": -6.0 if k % 2 == 0 else 4.0} for k in range(4)]


def test_the_charge_a_load_asked_for_while_the_charge_fet_was_off_is_told(tmp_path, short_set):
    """Decided by the lead on 2026-11-29. A load that returns current met a charge FET that was off, and the run
    declares no load that regenerates, so CHK-REFUSED-CHARGE did not run: the run folder now says for how long and how
    much, that nothing judges it, and where to declare the load. With the declaration the numbers are the check's."""
    from bms_core.oracle.refused_charge import refused_charge_check, regeneration_limit

    rs = load_requirement_set(short_set)
    log, current, schedule = _braking_load()
    run = _write_run(tmp_path / "RUN-BRAKES", log, current, rs_path=short_set, verifies=["REQ-CUV-TRIP-01"])
    assert recovery.run_advice(["REQ-CUV-TRIP-01"], rs, run, scenario_id="SCN-MADE-01", schedule=schedule) == "recovery_advice.json"
    doc = recovery.read_advice(run)
    assert _errors(doc) == [] and doc["advice"] == []
    told = doc["refused_charge_use"]
    # refused: ticks 31 to 39 and 60 to 79, at 4 A
    assert {k: v for k, v in told.items() if k != "text"} == {
        "request_from": "the job", "refused_s": pytest.approx(2.9), "stretches": 2, "longest_stretch_s": pytest.approx(2.0),
        "longest_stretch_from_s": pytest.approx(6.0), "first_time_s": pytest.approx(3.1), "peak_refused_a": 4.0, "peak_tick": 31,
        "refused_charge_as": pytest.approx(11.6), "before_first_connection_s": 0.0, "declared": None}
    (line,) = told["text"]
    assert line.startswith("charge FET off while the load asked to charge: 2.9 s in all, 2 s without a break, up to 4.00 A "
                           "(11.6 A s that found no way into the pack; first at 3.1 s).")
    # ("... on the pack page of the app ..." until 2026-11-29: the inputs moved from page 1 to page 5 of the app)
    assert line.endswith("The run declares no load that regenerates, so nothing judges it: declare the load on the run page of "
                         "the app (pack.regeneration of a scenario file: the capacitance at the terminals and the voltage the "
                         "open charge FET takes) to have it judged.")
    assert f"  {line}" in recovery.advice_lines(doc) and line.isascii()
    assert doc["body_diode_use"]["by_fet"]["charge"]["conducting_s"] == pytest.approx(2.0)      # ticks 40 to 59, as before

    limit = regeneration_limit({"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0})
    declared = recovery.advice_document(["REQ-CUV-TRIP-01"], rs, run, schedule=schedule, regeneration=limit)
    assert _errors(declared) == [] and declared["refused_charge_use"]["declared"] == limit
    judged = refused_charge_check(SignalLog.from_csv(run / "signals.csv", rs.ts_s), schedule, limit, "REQ-A")
    assert judged.verdict == "FAIL"
    for key in ("refused_s", "longest_stretch_s", "peak_refused_a", "peak_tick", "refused_charge_as", "before_first_connection_s"):
        assert declared["refused_charge_use"][key] == judged.measured[key], key
    (line,) = declared["refused_charge_use"]["text"]
    assert ("The run declares such a load (1000 uF at the terminals, 40 V across the open charge FET): CHK-REFUSED-CHARGE of "
            "this run judges it.") in line and "declare the load" not in line


def test_a_run_with_separate_paths_is_told_that_nothing_judges_the_refused_charge(tmp_path, short_set):
    """Decided by the lead on 2026-11-29. With a charge path and a discharge path of their own every path has one FET,
    and the current a load returns comes back through the discharge path: the open charge FET refuses nothing, so such
    a run gets no CHK-REFUSED-CHARGE, whatever it declares. Its folder says what the numbers then are: charge that the
    pack model, which has one path, did not let in."""
    from bms_core.oracle.refused_charge import regeneration_limit

    rs = load_requirement_set(short_set)
    log, current, schedule = _braking_load()
    run = _write_run(tmp_path / "RUN-BRAKES", log, current, rs_path=short_set, verifies=["REQ-CUV-TRIP-01"])
    limit = regeneration_limit({"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0})
    one_path = recovery.advice_document(["REQ-CUV-TRIP-01"], rs, run, schedule=schedule)["refused_charge_use"]
    numbers = {k: v for k, v in one_path.items() if k not in ("text", "declared")}
    for declared in (None, limit):
        doc = recovery.advice_document(["REQ-CUV-TRIP-01"], rs, run, schedule=schedule, regeneration=declared, parallel=True)
        assert _errors(doc) == [] and doc["fet_arrangement"] == "parallel" and "body_diode_use" not in doc
        told = doc["refused_charge_use"]
        assert told["declared"] == declared                                 # what the run declares is still told
        assert {k: v for k, v in told.items() if k not in ("text", "declared")} == numbers         # the same ticks
        (line,) = told["text"]
        assert line.startswith("charge FET off while the load asked to charge: 2.9 s in all, 2 s without a break, up to 4.00 A "
                               "(11.6 A s that found no way into the pack; first at 3.1 s). The run declares separate charge and "
                               "discharge paths: there the current a load returns comes back through the discharge path and "
                               "charges the pack, whatever the charge FET does.")
        assert line.endswith("The pack model has one path and let that current vanish instead: the run shows less charge than "
                             "such a pack would take, and nothing judges it.")
        assert "CHK-REFUSED-CHARGE" not in line and "declare the load" not in line and line.isascii()
        assert f"  {line}" in recovery.advice_lines(doc)
        # a document without the line (another writer) gets the same one from its numbers and its arrangement
        bare = {**doc, "refused_charge_use": {k: v for k, v in told.items() if k != "text"}}
        assert recovery.advice_lines(bare)[-1] == f"  {line}"


def test_a_refused_charge_is_told_only_for_a_load_that_returns_current(tmp_path, short_set):
    rs = load_requirement_set(short_set)
    log, current, schedule = _braking_load()
    run = _write_run(tmp_path / "RUN-BRAKES", log, current, rs_path=short_set, verifies=["REQ-CUV-TRIP-01"])
    # a charger stops by itself; a request that only charges is a charging source, not a load that returns current
    assert "refused_charge_use" not in recovery.advice_document(["REQ-CUV-TRIP-01"], rs, run, schedule=schedule, charger=True)
    only_charges = [{"from_s": 0.0, "a": 4.0}]
    assert "refused_charge_use" not in recovery.advice_document(["REQ-CUV-TRIP-01"], rs, run, schedule=only_charges)
    assert "refused_charge_use" not in recovery.advice_document(["REQ-CUV-TRIP-01"], rs, run)               # no request known
    # a run in which only the refused charge is to be told has a file all the same: the charge FET off, no discharge
    n = 40
    charge = np.ones(n)
    charge[5:] = 0
    request = np.where(np.arange(n) < 3, -2.0, 4.0)
    current = np.where(np.arange(n) < 3, -2.0, np.where(np.arange(n) <= 5, 4.0, 0.0))
    quiet = _write_run(tmp_path / "RUN-ONLY-REFUSED", replace(_inputs(n, current=current), charge_enable=charge.astype(int)),
                       current, rs_path=short_set, verifies=["REQ-CUV-TRIP-01"])
    schedule = [{"from_s": 0.0, "a": -2.0}, {"from_s": 0.3, "a": 4.0}]
    assert request[6] == 4.0 and recovery.advice_document(["REQ-CUV-TRIP-01"], rs, quiet) is None
    doc = recovery.advice_document(["REQ-CUV-TRIP-01"], rs, quiet, schedule=schedule)
    assert _errors(doc) == [] and list(doc) == ["schema", "run_id", "scenario_id", "reqset", "body_diode", "what_it_is", "advice",
                                                "refused_charge_use"]
    assert doc["refused_charge_use"]["refused_s"] == pytest.approx(3.4)                         # ticks 6 to 39


def test_a_run_folder_without_the_file_tells_the_refused_charge_from_its_job(tmp_path, short_set):
    rs = load_requirement_set(short_set)
    log, current, schedule = _braking_load()
    run = _write_run(tmp_path / "RUN-BRAKES", log, current, rs_path=short_set, verifies=["REQ-CUV-TRIP-01"])
    assert "refused_charge_use" not in recovery.advice_of_folder(run)               # the job of the helper has no request
    job = _json(run / "job.json")
    job["stimulus"] = {"mode": "plant", "stop_time_s": 8.0, "ts_s": TS, "request": {"t": [0.0, 2.0, 4.0, 6.0],
                                                                                   "i_a": [-6.0, 4.0, -6.0, 4.0]}}
    (run / "job.json").write_text(json.dumps(job), encoding="utf-8")
    before = sorted(p.name for p in run.iterdir())
    doc = recovery.advice_of_folder(run)
    assert _errors(doc) == [] and doc["refused_charge_use"]["refused_s"] == pytest.approx(2.9)
    assert doc["refused_charge_use"]["declared"] is None and sorted(p.name for p in run.iterdir()) == before
    job["stimulus"]["charger"] = {"group_voltage_v": 4.2}
    (run / "job.json").write_text(json.dumps(job), encoding="utf-8")
    assert "refused_charge_use" not in recovery.advice_of_folder(run)               # a charger stops by itself


def test_what_cannot_be_worked_out_is_said_in_the_file(tmp_path, short_set):
    run = _cuv_run(tmp_path, short_set, "RUN-BROKEN")
    rs = load_requirement_set(short_set)
    text = (run / "signals.csv").read_text(encoding="utf-8").replace("charge_enable", "charge_enabled", 1)
    (run / "signals.csv").write_text(text, encoding="utf-8", newline="")
    assert recovery.run_advice(["REQ-CUV-TRIP-01"], rs, run, scenario_id="SCN-MADE-01") == "recovery_advice.json"
    doc = recovery.read_advice(run)
    assert _errors(doc) == [] and doc["advice"] == [] and doc["error"].startswith("KeyError")
    assert recovery.advice_lines(doc) == [f"  recovery advice: not worked out ({doc['error']})"]


def test_an_older_run_folder_is_read_from_its_logs_and_nothing_is_written(tmp_path, short_set):
    run = _cuv_run(tmp_path, short_set, "RUN-OLD")
    rs = load_requirement_set(short_set)
    before = sorted(p.name for p in run.iterdir())
    doc = recovery.advice_of_folder(run)
    assert doc == recovery.advice_document(["REQ-CUV-TRIP-01"], rs, run, diode=body_diode_limit(DIODE), scenario_id="SCN-MADE-01")
    assert doc["advice"][0]["diode"]["declared"]["max_power_w"] == 2.5       # the diode its job declares
    assert sorted(p.name for p in run.iterdir()) == before
    # a folder that has the file is read from it
    marked = dict(doc, scenario_id="FROM-THE-FILE")
    recovery.write_advice(run, marked)
    assert recovery.advice_of_folder(run)["scenario_id"] == "FROM-THE-FILE"
    (run / "recovery_advice.json").unlink()
    # a requirement set that is no longer the one of the run, a Tier A record and a folder without a record give nothing
    rec = _json(run / "run_record.json")
    assert recovery.advice_of_folder(run, {**rec, "reqset": {**rec["reqset"], "sha256": "00" * 32}}) is None
    assert recovery.advice_of_folder(run, {**rec, "tier": "A"}) is None
    assert recovery.advice_of_folder(tmp_path / "nowhere") is None


# ----------------------------------------------------------------------------- a judged run, the command line, the report
def test_a_judged_run_gets_the_file_and_its_record_keeps_every_key(tmp_path, fake_engine):  # noqa: F811
    """run_tier_b with the recorded engine result of SCN-COV-CL-301: COV trips on tick 49 and the run ends 7.1 s later
    with the charge cut. The file is written; the record names nothing new."""
    from bms_core.tier_b import run_tier_b
    rs = load_requirement_set(M50T)
    rec = run_tier_b(ScenarioSpec.load(SCENARIO), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN-N", coverage=True)
    assert rec["engine"]["engine_status"] == "ok"
    assert set(rec) == OLD_RECORD_KEYS and set(rec["results"]) == OLD_RESULTS_KEYS
    assert rec["artifacts"] == {"job": "job.json", "signals_csv": "signals.csv", "plant_csv": "plant.csv", "engine_result": "result.json"}
    written = (tmp_path / "RUN-N" / "run_record.json").read_text(encoding="utf-8")
    assert "recovery_advice" not in written and "body_diode_use" not in written
    doc = recovery.read_advice(tmp_path / "RUN-N")
    assert _errors(doc) == [] and doc["scenario_id"] == "SCN-COV-CL-301" and doc["reqset"]["id"] == rs.id
    (e,) = doc["advice"]
    assert e["req_id"] == "REQ-COV-TRIP-01" and e["trip"]["tick"] == 49 and not e["recovery"]["recovered"]
    assert e["closest"]["short_by"] == pytest.approx(0.064, abs=1e-3) and e["diode"]["conducting_s"] == 0.0
    assert e["return"]["cut_current_a"] == 8.0 and e["return"]["still_moving"] and not e["return"]["past_the_level"]
    assert "body_diode_use" not in doc                         # nothing passed a body diode in that run


def test_run_b_prints_the_lines_of_a_run_that_has_them(tmp_path, fake_engine, capsys):  # noqa: F811
    from bms_core.cli import main
    main(["run-b", str(SCENARIO), "--reqset", str(M50T), "--out", str(tmp_path / "runs"), "--no-coverage"])
    out = capsys.readouterr().out
    assert ("  recovery advice (information, not a verdict): REQ-COV-TRIP-01: COV did not recover in this run: recovery level "
            "4.100 V; lowest highest-cell voltage after the trip 4.164 V; short of the recovery level by 0.064 V") in out
    assert "    While COV was tripped the charge FET was off and no discharge current passed its body diode." in out
    assert "    A recovery level at or above 4.165 V would have recovered in this run" in out
    assert "    After the trip cut 8.00 A, the signal returned to 4.164 V by itself within 7.1 s" in out
    assert "body diode of the" not in out
    assert out.index("recovery advice") < out.index("run_record.json")


def _stamps(html: str) -> str:
    return re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", "<time>", html)


def test_the_report_shows_the_section_only_for_a_run_that_has_the_file(tmp_path, short_set, monkeypatch):
    from bms_core.report import build_report
    from bms_core.report import render
    rs = load_requirement_set(short_set)
    with_file = _cuv_run(tmp_path, short_set, "RUN-WITH")
    recovery.run_advice(["REQ-CUV-TRIP-01"], rs, with_file, diode=body_diode_limit(DIODE), scenario_id="SCN-MADE-01")
    without = _cuv_run(tmp_path, short_set, "RUN-WITHOUT")
    html = build_report(out=tmp_path / "both.html", runs=[with_file, without], reqset=short_set).read_text(encoding="utf-8")
    assert html.count("Recovery advice and body diode use (information, not a verdict).") == 1
    assert "<strong>REQ-CUV-TRIP-01: CUV did not recover in this run</strong>" in html
    assert "recovery level 2.700 V; highest lowest-cell voltage after the trip 2.660 V; short of the recovery level by 0.040 V" in html
    assert "<th>recovery level</th><th>reached in this run</th><th>current through the body diode</th><th>heat in the diode</th>" in html
    assert "<td>2.700 V (now)</td><td>not reached</td><td>at least 6 s</td><td>at least 24 J</td>" in html
    assert ("<div class=\"muted\">While CUV was tripped the discharge FET was off, and 4.00 A of charge current passed its body "
            "diode for 6 s (from 2 s to 7.9 s).</div>") in html
    assert "body diode of the discharge FET: 6 s in all, 6 s without a break, up to 4.00 A" in html
    # a report of runs without the file is the report of the template without that section
    plain = build_report(out=tmp_path / "plain.html", runs=[without], reqset=short_set).read_text(encoding="utf-8")
    assert "Recovery advice" not in plain and "body diode of the" not in plain
    template = (render.TEMPLATE_DIR / "report.html.j2").read_text(encoding="utf-8")
    block = re.compile(r"\{% if r\.recovery %\}.*?\{% endfor %\}\{% endif %\}(?=<div class=\"muted\">artifacts)", re.S)
    assert len(block.findall(template)) == 1
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "report.html.j2").write_text(block.sub("", template), encoding="utf-8", newline="")
    monkeypatch.setattr(render, "TEMPLATE_DIR", tmp_path / "templates")
    before = build_report(out=tmp_path / "before.html", runs=[without], reqset=short_set).read_text(encoding="utf-8")
    assert _stamps(before) == _stamps(plain)
    assert render._run_recovery(without) is None and render._run_recovery(tmp_path / "nowhere") is None


# ----------------------------------------------------------------------------- a trial of another level
def _sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def test_a_trial_copy_differs_in_the_one_level_and_changes_no_file(tmp_path):
    params = _json(PARAMS)
    before_set, before_params = _sha(M50T), copy.deepcopy(params)
    trial = recovery.trial_inputs(M50T, params, "REQ-CUV-TRIP-01", 2.6, tmp_path / "trial", of_run="RUN-20261124-0007")
    assert _sha(M50T) == before_set and params == before_params
    assert set(trial) == {"reqset_path", "reqset_id", "dut_params", "slot", "channel", "level", "was", "note"}
    assert trial["reqset_id"] == "REQSET-M50T-3S4P-V0-TRIAL-CUV-REC-2600MV" and trial["reqset_path"].name == trial["reqset_id"] + ".yaml"
    assert trial["reqset_path"].parent == tmp_path / "trial" and (trial["slot"], trial["channel"], trial["level"], trial["was"]) == (3, "CUV", 2.6, 2.7)
    base, copy_ = load_requirement_set(M50T), load_requirement_set(trial["reqset_path"])
    assert copy_.id == trial["reqset_id"] and copy_.version == base.version
    assert copy_.meta["note"] == trial["note"] and "TRIAL COPY of REQSET-M50T-3S4P-V0" in trial["note"]
    assert "the recovery level of REQ-CUV-TRIP-01 is 2.6 V instead of 2.7 V, tried after run RUN-20261124-0007" in trial["note"]
    assert [r.id for r in copy_.requirements] == [r.id for r in base.requirements]
    for mine, theirs in zip(copy_.requirements, base.requirements):
        assert mine.usable == theirs.usable
        if mine.id != "REQ-CUV-TRIP-01":
            assert oracle_view(mine) == oracle_view(theirs), mine.id
    changed, was = oracle_view(copy_.by_id("REQ-CUV-TRIP-01")), oracle_view(base.by_id("REQ-CUV-TRIP-01"))
    assert changed["recovery"]["condition"]["threshold"]["value"] == 2.6 and was["recovery"]["condition"]["threshold"]["value"] == 2.7
    for key in ("condition", "qualification", "tolerance", "expected_outputs", "applicability"):
        assert changed[key] == was[key], key
    assert {k: v for k, v in changed["recovery"].items() if k != "condition"} == {k: v for k, v in was["recovery"].items() if k != "condition"}
    assert changed["recovery"]["condition"]["operator"] == was["recovery"]["condition"]["operator"]
    assert changed["recovery"]["condition"]["threshold"]["source"]["doc"] == "trial value"
    # the DUT configuration: that slot and nothing else, and it is what the copy derives
    assert trial["dut_params"]["thresholds"] == [*params["thresholds"][:3], 2.6, *params["thresholds"][4:]]
    assert trial["dut_params"]["delays"] == params["delays"] and "TRIAL: the recovery level of CUV (slot 3) is 2.6 V" in trial["dut_params"]["_comment"]
    assert derive_dut_config(copy_, temperature_c=25.0, np_cells=4)["thresholds"] == trial["dut_params"]["thresholds"]
    # the same for COV, whose recovery side is below its trip level
    cov = recovery.trial_inputs(M50T, params, "REQ-COV-TRIP-01", 4.15, tmp_path / "trial")
    assert (cov["slot"], cov["channel"], cov["was"]) == (1, "COV", 4.1) and cov["dut_params"]["thresholds"][1] == 4.15
    assert cov["reqset_id"] == "REQSET-M50T-3S4P-V0-TRIAL-COV-REC-4150MV" and "tried after run" not in cov["note"]
    assert recovery.slot_of("UT") == 11 and recovery.slot_of("COV") == 1


@pytest.mark.parametrize("req_id, level, words", [
    ("REQ-CUV-TRIP-01", 2.4, "must be above its trip level 2.5 V, not 2.4 V"),
    ("REQ-CUV-TRIP-01", 2.5, "must be above its trip level 2.5 V"),
    ("REQ-COV-TRIP-01", 4.3, "must be below its trip level 4.2 V, not 4.3 V"),
    ("REQ-CUV-TRIP-01", float("nan"), "must be above its trip level"),
    ("REQ-CUV-TRIP-01", "a lot", "a recovery level must be a number"),
    ("REQ-NOPE-01", 2.6, "holds no REQ-NOPE-01"),
    ("REQ-FET-LOGIC-01", 2.6, "is no trip requirement with a recovery level"),
])
def test_what_cannot_be_tried_is_refused_and_writes_nothing(tmp_path, req_id, level, words):
    with pytest.raises(ValueError, match=re.escape(words)):
        recovery.trial_inputs(M50T, _json(PARAMS), req_id, level, tmp_path / "trial")
    assert not (tmp_path / "trial").exists()


def test_a_derived_profile_a_trial_of_a_trial_and_a_short_configuration_are_refused(tmp_path):
    params = _json(PARAMS)
    with pytest.raises(ValueError, match="is a derived safety profile"):
        recovery.trial_inputs(SAFETY, params, load_requirement_set(SAFETY).trips()[0].id, 4.0, tmp_path / "a")
    first = recovery.trial_inputs(M50T, params, "REQ-CUV-TRIP-01", 2.6, tmp_path / "b")
    with pytest.raises(ValueError, match="is a trial copy already"):
        recovery.trial_inputs(first["reqset_path"], first["dut_params"], "REQ-CUV-TRIP-01", 2.65, tmp_path / "b")
    with pytest.raises(ValueError, match=r"has no recovery slot for CUV \(2 thresholds\)"):
        recovery.trial_inputs(M50T, {"thresholds": [4.2, 4.1], "delays": [50, 20]}, "REQ-CUV-TRIP-01", 2.6, tmp_path / "c")
    assert not (tmp_path / "a").exists() and not (tmp_path / "c").exists()


def test_the_scenario_of_a_trial_is_the_one_the_run_was_recorded_as():
    spec = ScenarioSpec.load(SCENARIO)
    assert recovery.trial_spec(spec, {"engine": {"engine_status": "ok", "stop_time_s": 12.0}}) is spec
    assert recovery.trial_spec(spec, None) is spec
    ended = recovery.trial_spec(spec, {"engine": {"stop_time_s": 6.5, "live": {"stopped_on_request": True}}})
    assert ended is not spec and ended.stimulus["stop_time_s"] == 6.5 and spec.stimulus["stop_time_s"] == 12.0


def test_rows_that_put_a_run_next_to_its_trial(tmp_path, short_set):
    rs = load_requirement_set(short_set)
    first = recovery.advice_document(["REQ-CUV-TRIP-01"], rs, _cuv_run(tmp_path, short_set, "RUN-1"), diode=body_diode_limit(DIODE))
    second = recovery.advice_document(["REQ-CUV-TRIP-01"], rs, _cuv_run(tmp_path, short_set, "RUN-2", end_v=2.85),
                                      diode=body_diode_limit(DIODE))
    a, b = first["advice"][0], second["advice"][0]
    assert b["recovery"]["recovered"] and b["text"]["title"].startswith("CUV recovered ")
    assert recovery.comparison_rows([("RUN-1 (this run)", a), ("RUN-2 (trial)", b), ("RUN-3", None)]) == [
        {"run": "RUN-1 (this run)", "recovery level": "2.700 V", "recovered at": "not in the run",
         "current through the body diode": "6 s", "heat in the diode": "24 J"},
        {"run": "RUN-2 (trial)", "recovery level": "2.700 V", "recovered at": f"{b['recovery']['at_s']:g} s",
         "current through the body diode": f"{b['diode']['conducting_s']:g} s", "heat in the diode": f"{b['diode']['heat_j']:.0f} J"}]
