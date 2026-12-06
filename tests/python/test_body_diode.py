"""The body diode limit of a pack whose FETs are back to back (bms_core/oracle/body_diode.py, CHK-BODY-DIODE).

What these tests hold:

* a limit is checked and written in one form, and a limit that cannot be used is refused with what is wrong with it;
* a tick counts as "through a body diode" when exactly one enable of the tick before was on and the current of the
  tick flows in the direction the open FET does not block; the first tick, a current below the residual level and a
  tick with both FETs on or both off do not count;
* FAIL BODY_DIODE_OVER_LIMIT when the declared forward voltage times the current is above the declared power on
  consecutive ticks that span more than the declared time; PASS otherwise, also when nothing passed a diode;
* the current is that of the plant log, and without one the pack current the DUT got, and the reason says which;
* a job carries the limit of its scenario and a job without it keeps the form it had; a closed-loop run that declares
  the limit gets the check after every other check, and a run that declares none is judged as before;
* a run that gave its DUT a command from outside the pack is judged on the whole run, the ticks after the command
  included, while its requirements are judged on the part before it (decided by the lead on 2026-12-05);
* the check registry and the job schema know the check and the key.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import jsonschema
import numpy as np
import pytest
import yaml

from bms_core.oracle import FAIL, INCONCLUSIVE, PASS
from bms_core.oracle.applicability import body_diode_of, tier_b_conditions
from bms_core.oracle.body_diode import RESIDUAL_A, body_diode_check, body_diode_limit
from bms_core.oracle.checks import SignalLog
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import ScenarioSpec
from bms_core.tier_b import judge_tier_b_full, scenario_to_job
from test_start_state import CL_SCENARIO

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
LIMIT = {"forward_voltage_v": 1.0, "max_power_w": 5.0}
TS = 0.1


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _errors(schema_rel: str, instance) -> list[str]:
    schema = _json(CONTRACTS / schema_rel)
    return [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(instance)]


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


def _log(n: int, *, charge=None, discharge=None, current=None) -> SignalLog:
    """A log of ``n`` ticks: both enables on and no current unless given (lists or arrays of n values)."""
    signals = {} if current is None else {"pack_current_a": np.asarray(current, dtype=float)}
    return SignalLog(t=np.arange(n) * TS, ts_s=TS, signals=signals, tripped={},
                     charge_enable=np.ones(n) if charge is None else np.asarray(charge, dtype=float),
                     discharge_enable=np.ones(n) if discharge is None else np.asarray(discharge, dtype=float),
                     status=np.zeros(n), fault_mask=np.zeros(n))


def _plant(n: int, current) -> dict:
    """A plant log on the 0.05 s grid whose current is ``current`` (n values, one per tick) held over each tick."""
    t = np.arange(2 * n - 1) * (TS / 2)
    return {"t": t, "i_pack_a": np.repeat(np.asarray(current, dtype=float), 2)[: len(t)]}


def _check(log, current, limit=None, *, plant=True):
    return body_diode_check(log, _plant(len(log.t), current) if plant else None, body_diode_limit(limit or LIMIT), "REQ-A")


# ----------------------------------------------------------------------------- the form of a limit
def test_a_limit_is_checked_and_written_in_one_form():
    assert body_diode_limit(None) is None
    assert body_diode_limit({"forward_voltage_v": 1, "max_power_w": 2.5}) == {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}
    assert body_diode_limit({"forward_voltage_v": 0.8, "max_power_w": 3, "for_s": 2}) == {"forward_voltage_v": 0.8, "max_power_w": 3.0,
                                                                                         "for_s": 2.0}


@pytest.mark.parametrize("raw, words", [
    ([1.0, 2.5], "must be a map"),
    ({"forward_voltage_v": 1.0, "max_power_w": 2.5, "resistance": 0.01}, "unknown key 'resistance'"),
    ({"max_power_w": 2.5}, "forward_voltage_v must be a voltage above 0"),
    ({"forward_voltage_v": 0, "max_power_w": 2.5}, "forward_voltage_v must be a voltage above 0"),
    ({"forward_voltage_v": 12.0, "max_power_w": 2.5}, "at most 5 V"),
    ({"forward_voltage_v": True, "max_power_w": 2.5}, "forward_voltage_v"),
    ({"forward_voltage_v": "1.0", "max_power_w": 2.5}, "forward_voltage_v"),
    ({"forward_voltage_v": 1.0}, "max_power_w must be a power above 0 W"),
    ({"forward_voltage_v": 1.0, "max_power_w": 0}, "max_power_w must be a power above 0 W"),
    ({"forward_voltage_v": 1.0, "max_power_w": float("nan")}, "max_power_w"),
    ({"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": -1}, "for_s must be a number of seconds >= 0"),
])
def test_a_limit_that_cannot_be_used_is_refused_with_what_is_wrong(raw, words):
    with pytest.raises(ValueError, match="body_diode") as e:
        body_diode_limit(raw)
    assert words in str(e.value)


# ----------------------------------------------------------------------------- which ticks pass a body diode
def test_a_run_in_which_no_current_passes_a_body_diode_passes():
    n = 40
    for charge, discharge, current in (
            (None, None, np.full(n, -20.0)),                                  # both FETs on: the channels carry the current
            (np.zeros(n), np.zeros(n), np.zeros(n)),                          # both off: nothing flows
            (np.zeros(n), None, np.zeros(n)),                                 # charge FET off, the pack rests
            (np.zeros(n), None, np.full(n, -RESIDUAL_A / 2))):                # ... or carries less than the residual level
        c = _check(_log(n, charge=charge, discharge=discharge), current)
        assert (c.check_id, c.verdict, c.reason_code) == ("CHK-BODY-DIODE", PASS, "OK")
        assert c.reason.startswith("no current passed a body diode") and "limit 5 W" in c.reason
        assert c.measured["by_fet"] == {"charge": {"conducting_s": 0.0}, "discharge": {"conducting_s": 0.0}}


def test_a_discharge_with_the_charge_fet_off_passes_the_diode_of_the_charge_fet():
    n = 60
    charge = np.ones(n)
    charge[10:] = 0                                   # the DUT turns the charge FET off in tick 10 (an over-voltage trip)
    current = np.zeros(n)
    current[:10] = 4.0                                # the pack was charged ...
    current[20:40] = -8.0                             # ... and discharges 8 A from tick 20 to tick 39
    c = _check(_log(n, charge=charge), current)
    assert (c.verdict, c.reason_code) == (FAIL, "BODY_DIODE_OVER_LIMIT")
    e = c.measured["by_fet"]["charge"]
    assert e == {"conducting_s": pytest.approx(2.0), "longest_stretch_s": pytest.approx(2.0), "peak_current_a": 8.0,
                 "peak_power_w": 8.0, "peak_tick": 20, "mean_current_a": 8.0, "over_limit_s": pytest.approx(2.0),
                 "first_over_tick": 20, "first_over_time_s": pytest.approx(2.0), "first_over_stretch_s": pytest.approx(2.0)}
    assert c.measured["by_fet"]["discharge"] == {"conducting_s": 0.0} and c.measured["current_from"] == "the plant log"
    assert c.expected == {"forward_voltage_v": 1.0, "max_power_w": 5.0, "for_s": 0.0, "current_at_the_limit_a": 5.0}
    assert c.reason.startswith("the charge FET was off and the discharge FET on while the pack discharged: its body diode "
                               "carried up to 8.00 A (8.00 W at 1 V) for 2 s in all, 2 s without a break; above the declared "
                               "5 W for 2 s from tick 20 (2 s)")
    # the same run with a FET that takes it
    c = _check(_log(n, charge=charge), current, {"forward_voltage_v": 1.0, "max_power_w": 10.0})
    assert (c.verdict, c.reason_code) == (PASS, "OK") and "limit 10 W, not exceeded" in c.reason
    assert "first_over_tick" not in c.measured["by_fet"]["charge"] and c.measured["by_fet"]["charge"]["over_limit_s"] == 0.0
    # a lower forward voltage is a lower power at the same current
    c = _check(_log(n, charge=charge), current, {"forward_voltage_v": 0.6, "max_power_w": 5.0})
    assert c.verdict == PASS and c.measured["by_fet"]["charge"]["peak_power_w"] == pytest.approx(4.8)


def test_a_charge_with_the_discharge_fet_off_passes_the_diode_of_the_discharge_fet():
    n = 50
    discharge = np.ones(n)
    discharge[5:] = 0                                 # an under-voltage trip: the discharge FET is off from tick 5
    current = np.zeros(n)
    current[15:30] = 6.0                              # a charger then charges the pack through the body diode
    c = _check(_log(n, discharge=discharge), current)
    assert (c.verdict, c.reason_code) == (FAIL, "BODY_DIODE_OVER_LIMIT")
    assert c.measured["by_fet"]["charge"] == {"conducting_s": 0.0}
    assert c.measured["by_fet"]["discharge"]["peak_current_a"] == 6.0 and c.measured["by_fet"]["discharge"]["first_over_tick"] == 15
    assert c.reason.startswith("the discharge FET was off and the charge FET on while the pack was charged")


def test_the_current_of_a_tick_flowed_with_the_enables_of_the_tick_before():
    """The plant applies an enable from the tick after the one that gave it: the current of the tick in which a FET
    goes off still passed its channel, and the first tick has no tick before it."""
    n = 30
    charge = np.ones(n)
    charge[10:] = 0
    current = np.zeros(n)
    current[10] = -8.0                                # only in the tick the FET goes off: through the channel
    assert _check(_log(n, charge=charge), current).reason.startswith("no current passed a body diode")
    current[11] = -8.0                                # one tick later the FET is open
    c = _check(_log(n, charge=charge), current)
    assert c.verdict == FAIL and c.measured["by_fet"]["charge"]["conducting_s"] == pytest.approx(0.1)
    assert c.measured["by_fet"]["charge"]["first_over_tick"] == 11
    first = np.zeros(n)
    first[0] = -8.0                                   # the first tick is not judged, whatever its enables
    assert _check(_log(n, charge=np.zeros(n)), first).reason.startswith("no current passed a body diode")
    # a FET that is on again: the tick after it came back passes the channel
    back = np.ones(n)
    back[10:20] = 0
    current = np.full(n, -8.0)
    c = _check(_log(n, charge=back), current)
    assert c.measured["by_fet"]["charge"]["conducting_s"] == pytest.approx(1.0) and c.measured["by_fet"]["charge"]["first_over_tick"] == 11


def test_the_power_may_be_above_the_limit_for_the_declared_time():
    n = 100
    charge = np.zeros(n)
    current = np.zeros(n)
    current[10:20] = -8.0                             # 1.0 s above 5 W
    current[40:71] = -8.0                             # 3.1 s above 5 W
    log = _log(n, charge=charge)
    assert _check(log, current, {**LIMIT, "for_s": 0}).verdict == FAIL
    c = _check(log, current, {**LIMIT, "for_s": 3.0})
    assert c.verdict == FAIL and c.measured["by_fet"]["charge"]["first_over_tick"] == 40           # the first stretch is short enough
    assert c.measured["by_fet"]["charge"]["first_over_stretch_s"] == pytest.approx(3.1)
    assert "limit 5 W for longer than 3 s" in c.reason
    c = _check(log, current, {**LIMIT, "for_s": 3.1})
    assert c.verdict == PASS and c.measured["by_fet"]["charge"]["over_limit_s"] == pytest.approx(4.1)
    assert "limit 5 W for longer than 3.1 s, not exceeded" in c.reason
    # exactly as long as the declared time is not longer than it
    assert _check(log, current[:30].tolist() + [0.0] * 70, {**LIMIT, "for_s": 1.0}).verdict == PASS


def test_without_a_plant_log_the_current_is_the_one_the_dut_got_and_without_any_the_check_is_not_judged():
    n = 30
    charge = np.zeros(n)
    current = np.full(n, -8.0)
    c = _check(_log(n, charge=charge, current=current), current, plant=False)
    assert c.verdict == FAIL and c.measured["current_from"].startswith("the pack current the DUT got")
    assert "the run has no plant log" in c.reason
    # the plant log wins over the DUT input: a sensor fault of the DUT input does not hide the current
    hidden = _check(_log(n, charge=charge, current=np.zeros(n)), current)
    assert hidden.verdict == FAIL and hidden.measured["current_from"] == "the plant log"
    c = _check(_log(n, charge=charge), current, plant=False)
    assert (c.verdict, c.reason_code, c.reason) == (INCONCLUSIVE, "MISSING_SIGNAL", "pack current")
    c = body_diode_check(_log(1, charge=[0.0], current=[-8.0]), None, body_diode_limit(LIMIT), "REQ-A")
    assert (c.verdict, c.reason_code) == (INCONCLUSIVE, "MISSING_SIGNAL")


# ----------------------------------------------------------------------------- the job and the judge
def _cl_spec(**pack) -> ScenarioSpec:
    spec = ScenarioSpec.load(CL_SCENARIO)
    spec.pack = {**spec.pack, **pack}
    return spec


def test_a_job_carries_the_limit_of_its_scenario_checked_and_in_one_form(rs):
    def job(**pack):
        return scenario_to_job(_cl_spec(**pack), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=True)

    plain = job()
    assert "body_diode" not in plain["pack"]
    declared = job(body_diode={"forward_voltage_v": 1, "max_power_w": 2.5})
    assert declared["pack"]["body_diode"] == {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}
    assert {k: v for k, v in declared["pack"].items() if k != "body_diode"} == plain["pack"]     # nothing else of the job changes
    assert {k: v for k, v in declared.items() if k != "pack"} == {k: v for k, v in plain.items() if k != "pack"}
    assert _errors("job/1/job.schema.json", declared) == [] and _errors("job/1/job.schema.json", plain) == []
    broken = json.loads(json.dumps(declared))
    broken["pack"]["body_diode"]["resistance_ohm"] = 0.01
    assert _errors("job/1/job.schema.json", broken)
    with pytest.raises(ValueError, match=r"pack\.body_diode\.max_power_w must be a power above 0 W"):
        job(body_diode={"forward_voltage_v": 1.0, "max_power_w": -1})


def test_the_conditions_of_a_run_hold_the_limit_only_when_the_run_declares_it():
    pack = {"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": [0.5]}
    plain = tier_b_conditions(pack, {"mode": "plant"})
    assert body_diode_of(plain) is None and "body_diode" not in plain.to_dict()
    cond = tier_b_conditions({**pack, "body_diode": {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}}, {"mode": "plant"})
    assert body_diode_of(cond) == {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}
    assert cond.to_dict()["body_diode"] == body_diode_of(cond) and cond.source["body_diode"] == "job.json pack.body_diode"
    unread = tier_b_conditions({**pack, "body_diode": {"forward_voltage_v": -1.0, "max_power_w": 2.5}}, {"mode": "plant"})
    assert body_diode_of(unread) is None and unread.not_declared["body_diode"].startswith("not read: body_diode.forward_voltage_v")
    assert body_diode_of(None) is None


def _recorded_run(folder: Path, rs, *, limit, discharge_a: float = 0.0) -> ScenarioSpec:
    """A run folder made of the recorded run of SCN-COV-CL-301 (121 ticks; over-voltage trips at tick 49 and turns the
    charge enable off, the discharge enable stays on). With ``discharge_a`` the plant log says that the pack then
    discharged that current from 6.0 s to 9.0 s. The job of the folder declares ``limit``."""
    folder.mkdir(parents=True)
    for name in ("signals.csv", "plant.csv", "result.json"):
        shutil.copyfile(RECORDED / name, folder / name)
    if discharge_a:
        lines = (folder / "plant.csv").read_text(encoding="utf-8").splitlines()
        header = lines[0].split(",")
        k_t, k_i = header.index("t"), header.index("i_pack_a")
        rows = [line.split(",") for line in lines[1:]]
        for row in rows:
            if 6.0 - 1e-9 <= float(row[k_t]) <= 9.0 + 1e-9:
                row[k_i] = repr(-abs(discharge_a))
        (folder / "plant.csv").write_text("\r\n".join([lines[0]] + [",".join(r) for r in rows]) + "\r\n", encoding="utf-8", newline="")
    spec = _cl_spec(**({"body_diode": limit} if limit else {}))
    job = scenario_to_job(spec, _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    (folder / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    return spec


def test_a_closed_loop_run_that_declares_the_limit_gets_the_check_after_every_other_check(rs, tmp_path):
    plain_spec = _recorded_run(tmp_path / "plain", rs, limit=None)
    verdict_plain, plain, _ = judge_tier_b_full(plain_spec, rs, tmp_path / "plain")
    assert "CHK-BODY-DIODE" not in [c.check_id for c in plain]                       # a run that declares none: as before

    spec = _recorded_run(tmp_path / "declared", rs, limit=LIMIT)
    assert _json(tmp_path / "declared" / "job.json")["pack"]["body_diode"] == body_diode_limit(LIMIT)
    verdict, checks, _ = judge_tier_b_full(spec, rs, tmp_path / "declared")
    assert [c.to_dict() for c in checks[:-1]] == [c.to_dict() for c in plain]         # every other check is the same
    last = checks[-1]
    assert (last.check_id, last.verdict, last.reason_code) == ("CHK-BODY-DIODE", PASS, "OK") and verdict == verdict_plain
    assert last.reason.startswith("no current passed a body diode") and last.req_id == ",".join(spec.verifies)

    over = _recorded_run(tmp_path / "over", rs, limit=LIMIT, discharge_a=8.0)
    verdict, checks, _ = judge_tier_b_full(over, rs, tmp_path / "over")
    last = checks[-1]
    assert (last.check_id, last.verdict, last.reason_code) == ("CHK-BODY-DIODE", FAIL, "BODY_DIODE_OVER_LIMIT") and verdict == FAIL
    e = last.measured["by_fet"]["charge"]
    assert e["peak_current_a"] == 8.0 and e["first_over_tick"] == 60 and e["conducting_s"] == pytest.approx(3.1)
    # the same current within what the declared FET takes
    within = _recorded_run(tmp_path / "within", rs, limit={"forward_voltage_v": 1.0, "max_power_w": 10.0}, discharge_a=8.0)
    verdict, checks, _ = judge_tier_b_full(within, rs, tmp_path / "within")
    assert (checks[-1].check_id, checks[-1].verdict) == ("CHK-BODY-DIODE", PASS) and "not exceeded" in checks[-1].reason


def give_command(folder: Path, tick: int, name: str = "charger_present") -> None:
    """commands.csv of a run folder in which the DUT was given the command ``name`` (default 0) with the value 1 from
    ``tick`` on, written as the engine writes it for a DUT with the command entry (CRLF). The other commands are left
    out of the file, so they count as kept at their defaults."""
    times = [line.split(",")[0] for line in (folder / "signals.csv").read_text(encoding="utf-8").splitlines()[1:]]
    rows = [f"{t},{1.0 if k >= tick else 0.0}" for k, t in enumerate(times)]
    (folder / "commands.csv").write_text("\r\n".join([f"t,cmd_{name}", *rows]) + "\r\n", encoding="utf-8", newline="")


#: what the reason of a check judged over the whole run ends with, for a command from outside the pack at a tick
WHOLE_RUN = ("; judged over the whole run: the command from outside the pack at tick {} ends only the part the "
             "requirements are judged on")


def test_a_command_from_outside_the_pack_does_not_end_the_part_the_check_judges(rs, tmp_path):
    """Decided by the lead on 2026-12-05. The DUT is told at tick 55 that a charger is connected, so the requirements
    are judged on the ticks before it; the body diode of the charge FET carries 8 A from 6.0 s on, after the command.
    Until then the check got the part before the command too and was PASS while the numbers of the run, counted over
    the whole run, had the limit exceeded. It reads the whole run now, and the reasons say so."""
    alone = _recorded_run(tmp_path / "alone", rs, limit=LIMIT, discharge_a=8.0)
    reference = judge_tier_b_full(alone, rs, tmp_path / "alone")[1][-1]           # the same run without the command
    told = _recorded_run(tmp_path / "told", rs, limit=LIMIT, discharge_a=8.0)
    give_command(tmp_path / "told", 55)
    verdict, checks, _ = judge_tier_b_full(told, rs, tmp_path / "told")
    last = checks[-1]
    assert (last.check_id, last.verdict, last.reason_code) == ("CHK-BODY-DIODE", FAIL, "BODY_DIODE_OVER_LIMIT") and verdict == FAIL
    assert last.measured == reference.measured and last.measured["by_fet"]["charge"]["first_over_tick"] == 60
    assert last.reason == reference.reason + WHOLE_RUN.format(55)

    # the requirements are judged on the part before the command, as in a run that declares no limit
    plain = _recorded_run(tmp_path / "plain", rs, limit=None, discharge_a=8.0)
    give_command(tmp_path / "plain", 55)
    plain_checks = judge_tier_b_full(plain, rs, tmp_path / "plain")[1]
    assert "CHK-BODY-DIODE" not in [c.check_id for c in plain_checks]
    response = next(c for c in plain_checks if c.check_id == "CHK-COMMAND-RESPONSE")
    assert (response.verdict, response.reason_code) == (INCONCLUSIVE, "REQ_UNDEFINED")
    assert response.reason.startswith("from tick 55 on") and response.reason.endswith("recorded, not judged")
    told_response = next(c for c in checks if c.check_id == "CHK-COMMAND-RESPONSE")
    assert told_response.reason == response.reason + "; CHK-BODY-DIODE judges the whole run, these ticks included"
    assert ([c.to_dict() for c in checks[:-1] if c.check_id != "CHK-COMMAND-RESPONSE"]
            == [c.to_dict() for c in plain_checks if c.check_id != "CHK-COMMAND-RESPONSE"])

    # a command in the first tick leaves the requirements no tick; the check still judges the whole run
    first = _recorded_run(tmp_path / "first", rs, limit=LIMIT, discharge_a=8.0)
    give_command(tmp_path / "first", 0)
    verdict, checks, _ = judge_tier_b_full(first, rs, tmp_path / "first")
    assert "CHK-COMMAND-RESPONSE" in [c.check_id for c in checks]
    assert (checks[-1].check_id, checks[-1].verdict) == ("CHK-BODY-DIODE", FAIL) and verdict == FAIL
    assert checks[-1].measured == reference.measured and checks[-1].reason == reference.reason + WHOLE_RUN.format(0)

    # a run without a command keeps the reason it had
    assert reference.reason.endswith("(limit 5 W; current from the plant log)")


def test_the_contracts_know_the_body_diode_check():
    registry = yaml.safe_load((CONTRACTS / "check_registry.yaml").read_text(encoding="utf-8"))
    entry = registry["checks"]["CHK-BODY-DIODE"]
    assert entry["status"] == "in force" and entry["tiers"] == ["B"] and entry["producers"] == ["ORC"]
    assert entry["reason_codes"] == {"OK": ["PASS"], "BODY_DIODE_OVER_LIMIT": ["FAIL"], "MISSING_SIGNAL": ["INCONCLUSIVE"]}
    assert "BODY_DIODE_OVER_LIMIT" in registry["reason_codes"]
    schema = _json(CONTRACTS / "job" / "1" / "job.schema.json")
    key = schema["$defs"]["pack"]["properties"]["body_diode"]
    assert key["required"] == ["forward_voltage_v", "max_power_w", "for_s"] and key["additionalProperties"] is False
