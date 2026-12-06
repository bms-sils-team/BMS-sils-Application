"""A charge current that the open charge FET refuses (bms_core/oracle/refused_charge.py, CHK-REFUSED-CHARGE).

What these tests hold:

* a declaration is checked and written in one form, and one that cannot be used is refused with what is wrong with it;
* the requested current of a run is read from the schedule of its conditions, held from each change to the next;
* a tick counts as refused when the charge enable of the tick before was off and the scenario asks for a charge
  current, from the tick at which a load can be on the pack: from the first tick for a pack that starts with its FETs
  on, also against a charge FET the DUT never turned on (decided by the lead on 2026-11-29; until then a request
  counted only after the DUT had turned its charge FET on once), and from the first turn-on of one of its FETs for a
  pack that starts with them off. A discharge request, a request below the residual level and the first tick do not
  count;
* without a limit the same ticks give the numbers a run folder keeps as information (refused_charge_use);
* a run that declares separate charge and discharge paths is not judged, whatever it declares (decided by the lead on
  2026-11-29: there the current a load returns comes back through the discharge path);
* the estimate is a capacitor at the terminals: a refused tick adds request x tick / C, a discharge request takes it
  off again, the charge FET turning on sets it to zero; FAIL REFUSED_CHARGE_OVER_VOLTAGE when it is above the declared
  voltage, with how long after the refusal began the limit is reached; PASS otherwise;
* INCONCLUSIVE MISSING_SIGNAL without a requested current;
* a job carries the declaration of its scenario and a job without it keeps the form it had; a closed-loop run that
  declares it gets the check after every other check, and a run that declares none is judged as before;
* a run that gave its DUT a command from outside the pack is judged on the whole run, the ticks after the command
  included (decided by the lead on 2026-12-05; until then on the part before the command, as its requirements are);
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
from bms_core.oracle.applicability import regeneration_declared, regeneration_of, tier_b_conditions
from bms_core.oracle.body_diode import RESIDUAL_A
from bms_core.oracle.checks import SignalLog
from bms_core.oracle.refused_charge import refused_charge_check, refused_charge_use, regeneration_limit, request_at_ticks
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import ScenarioSpec
from bms_core.tier_b import judge_tier_b_full, scenario_to_job
from test_body_diode import WHOLE_RUN, give_command
from test_start_state import CL_SCENARIO

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
LIMIT = {"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0}
TS = 0.1


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _errors(schema_rel: str, instance) -> list[str]:
    schema = _json(CONTRACTS / schema_rel)
    return [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(instance)]


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


def _log(n: int, *, charge=None, discharge=None) -> SignalLog:
    """A log of ``n`` ticks: both enables on unless given (lists or arrays of n values)."""
    return SignalLog(t=np.arange(n) * TS, ts_s=TS, signals={}, tripped={},
                     charge_enable=np.ones(n) if charge is None else np.asarray(charge, dtype=float),
                     discharge_enable=np.ones(n) if discharge is None else np.asarray(discharge, dtype=float),
                     status=np.zeros(n), fault_mask=np.zeros(n))


def _schedule(*levels) -> list:
    """The schedule of a run: (start in s, level in A) pairs, as its conditions hold it."""
    return [{"from_s": float(t0), "a": float(a)} for t0, a in levels]


def _check(log, schedule, limit=None, **start):
    """``start``: starts_off=True for a pack that starts with its FETs off (the default is a pack that starts on)."""
    return refused_charge_check(log, schedule, regeneration_limit(limit or LIMIT), "REQ-A", **start)


# ----------------------------------------------------------------------------- the form of a declaration
def test_a_declaration_is_checked_and_written_in_one_form():
    assert regeneration_limit(None) is None
    assert regeneration_limit({"bus_capacitance_f": 1e-3, "max_fet_voltage_v": 40}) == {"bus_capacitance_f": 0.001,
                                                                                        "max_fet_voltage_v": 40.0}


@pytest.mark.parametrize("raw, said", [
    ([0.001, 40.0], "regeneration must be a map with bus_capacitance_f and max_fet_voltage_v"),
    ({"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0, "bus_voltage_v": 60.0}, "regeneration has the unknown key 'bus_voltage_v'"),
    ({"max_fet_voltage_v": 40.0}, "regeneration.bus_capacitance_f must be a capacitance above 0 and at most 10 F"),
    ({"bus_capacitance_f": 0.0, "max_fet_voltage_v": 40.0}, "regeneration.bus_capacitance_f must be a capacitance above 0"),
    ({"bus_capacitance_f": 1000.0, "max_fet_voltage_v": 40.0}, "(farads: 1000 uF is 0.001), not 1000.0"),      # microfarads typed as farads
    ({"bus_capacitance_f": True, "max_fet_voltage_v": 40.0}, "regeneration.bus_capacitance_f must be a capacitance"),
    ({"bus_capacitance_f": 0.001}, "regeneration.max_fet_voltage_v must be a voltage above 0 and at most 2000 V"),
    ({"bus_capacitance_f": 0.001, "max_fet_voltage_v": -40.0}, "regeneration.max_fet_voltage_v must be a voltage above 0"),
    ({"bus_capacitance_f": 0.001, "max_fet_voltage_v": float("nan")}, "regeneration.max_fet_voltage_v must be a voltage above 0"),
])
def test_a_declaration_that_cannot_be_used_is_refused_with_what_is_wrong(raw, said):
    with pytest.raises(ValueError) as e:
        regeneration_limit(raw)
    assert said in str(e.value)


def test_the_request_of_a_run_is_held_from_each_change_to_the_next():
    t = np.arange(8) * TS
    req = request_at_ticks(_schedule((0.0, 0.0), (0.3, 5.0), (0.5, -2.0)), t)
    assert req.tolist() == [0.0, 0.0, 0.0, 5.0, 5.0, -2.0, -2.0, -2.0]
    assert request_at_ticks(_schedule((0.2, 3.0)), t).tolist() == [3.0] * 8                 # the first level also before its start
    assert request_at_ticks([], t) is None and request_at_ticks(None, t) is None
    assert request_at_ticks([{"from_s": 0.0}], t) is None and request_at_ticks(_schedule((1.0, 1.0), (0.5, 2.0)), t) is None


# ----------------------------------------------------------------------------- which ticks count
def test_a_charge_request_that_meets_a_charge_fet_the_dut_turned_off_is_over_the_limit_within_milliseconds():
    n = 40
    charge = np.ones(n)
    charge[10:] = 0.0                                          # the DUT turns its charge FET off in tick 10
    c = _check(_log(n, charge=charge), _schedule((0.0, 8.0)))
    assert (c.check_id, c.verdict, c.reason_code, c.req_id) == ("CHK-REFUSED-CHARGE", FAIL, "REFUSED_CHARGE_OVER_VOLTAGE", "REQ-A")
    m = c.measured
    # the enable of tick 10 holds for the request of tick 11: 29 refused ticks, and 8 A on 1000 uF is 40 V after 5 ms
    assert m["refusal_began_tick"] == 11 and m["first_over_tick"] == 11 and m["refused_s"] == pytest.approx(2.9)
    assert m["longest_stretch_s"] == pytest.approx(2.9) and m["peak_refused_a"] == 8.0
    assert m["refused_charge_as"] == pytest.approx(23.2) and m["time_to_limit_s"] == pytest.approx(0.005)
    assert m["before_first_connection_s"] == 0.0 and "max_rise_v" not in m
    assert c.expected == {"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0, "charge_at_the_limit_as": 0.04}
    assert c.reason.startswith("the charge FET was off while the scenario asked to charge: up to 8.00 A for 2.9 s in all, "
                               "2.9 s without a break (23.2 A s that found no way into the pack); a source that does not stop "
                               "raises the terminals by 40 V above the pack 5 ms after the refusal that began at tick 11 (1.1 s)")
    assert c.reason.endswith("(limit 40 V across the open charge FET, 1000 uF at the terminals; request from the job)")


def test_what_does_not_count_as_a_refused_charge():
    n = 30
    off = np.ones(n)
    off[5:] = 0.0
    # both FETs on: the current flows
    c = _check(_log(n), _schedule((0.0, 8.0)))
    assert (c.verdict, c.reason_code) == (PASS, "OK") and c.measured == {"request_from": "the job", "refused_s": 0.0,
                                                                         "before_first_connection_s": 0.0}
    assert c.reason.startswith("no charge request met a charge FET that was off (limit 40 V")
    # the charge FET off and the scenario asks for a discharge, for nothing, or for less than the residual level
    for level in (-8.0, 0.0, RESIDUAL_A / 2):
        assert _check(_log(n, charge=off), _schedule((0.0, level))).verdict == PASS
    # the request of the tick in which the FET turns off still met the enable of the tick before: one tick later
    late = _check(_log(n, charge=off), _schedule((0.0, 8.0), (0.6, 0.0)))
    assert late.verdict == PASS and late.measured["refused_s"] == 0.0
    one = _check(_log(n, charge=off), _schedule((0.0, 8.0), (0.7, 0.0)))
    assert one.verdict == FAIL and one.measured["refused_s"] == pytest.approx(0.1) and one.measured["refusal_began_tick"] == 6


def test_a_pack_that_starts_with_its_fets_off_is_not_judged_before_the_dut_connected_it():
    """(test_a_request_before_the_dut_first_turned_its_charge_fet_on_is_not_judged until 2026-11-29. The pack of these
    logs starts with its FETs off, which the check is now told: it did not know the start state before.)"""
    n = 60
    both = np.zeros(n)
    both[20:] = 1.0                                            # firmware that starts with its FETs off connects in tick 20
    early = ("; 0.8 s of charge request before the DUT first connected the pack (it starts with its FETs off) are not "
             "judged (limit")
    c = _check(_log(n, charge=both, discharge=both), _schedule((0.0, 0.0), (1.3, 1.6)), starts_off=True)
    assert (c.verdict, c.reason_code) == (PASS, "OK") and c.measured["refused_s"] == 0.0
    assert c.measured["before_first_connection_s"] == pytest.approx(0.8)                    # ticks 13 to 20
    assert c.reason.startswith("no charge request met a charge FET that was off" + early + " 40 V")
    charge = both.copy()
    charge[40:] = 0.0                                          # and turns the charge FET off later: that part is judged
    c = _check(_log(n, charge=charge, discharge=both), _schedule((0.0, 0.0), (1.3, 1.6)), starts_off=True)
    assert c.verdict == FAIL and c.measured["refusal_began_tick"] == 41 and c.measured["before_first_connection_s"] == pytest.approx(0.8)
    assert c.measured["refused_s"] == pytest.approx(1.9) and c.measured["time_to_limit_s"] == pytest.approx(0.025)
    assert early in c.reason
    # a DUT that never connects the pack at all: no load was ever on it
    never = _check(_log(n, charge=np.zeros(n), discharge=np.zeros(n)), _schedule((0.0, 5.0)), starts_off=True)
    assert never.verdict == PASS and never.measured["before_first_connection_s"] == pytest.approx(5.9)


def test_a_charge_fet_the_dut_never_turns_on_is_judged_once_a_load_can_be_on_the_pack():
    """Decided by the lead on 2026-11-29. Firmware that keeps its charge FET off while a load runs (on only with a
    charger, for example) refuses the regeneration of that load from the start. Until then a request counted only
    after the DUT had turned its charge FET on once, so such firmware got PASS with "... s are not judged"."""
    n = 60
    never = np.zeros(n)
    # a pack that starts with its FETs on is connected from the first tick: every request counts
    c = _check(_log(n, charge=never), _schedule((0.0, 5.0)))
    assert (c.verdict, c.reason_code) == (FAIL, "REFUSED_CHARGE_OVER_VOLTAGE")
    m = c.measured
    assert m["refused_s"] == pytest.approx(5.9) and m["refusal_began_tick"] == 1 and m["before_first_connection_s"] == 0.0
    assert m["time_to_limit_s"] == pytest.approx(0.008) and "not judged" not in c.reason      # 5 A on 1000 uF: 40 V after 8 ms
    # and so does it when the DUT turns both FETs off from its first tick: the request is what the source does
    assert _check(_log(n, charge=never, discharge=never), _schedule((0.0, 5.0))).measured["refused_s"] == pytest.approx(5.9)
    # a pack that starts with its FETs off: from the first tick after the DUT had its discharge FET on, a load runs
    discharge = np.zeros(n)
    discharge[5:] = 1.0
    c = _check(_log(n, charge=never, discharge=discharge), _schedule((0.0, 5.0)), starts_off=True)
    assert (c.verdict, c.reason_code) == (FAIL, "REFUSED_CHARGE_OVER_VOLTAGE")
    m = c.measured
    assert m["refusal_began_tick"] == 6 and m["refused_s"] == pytest.approx(5.4) and m["before_first_connection_s"] == pytest.approx(0.5)
    assert "; 0.5 s of charge request before the DUT first connected the pack (it starts with its FETs off) are not judged" in c.reason


def test_without_a_limit_the_same_ticks_are_told_as_information():
    n = 60
    charge = np.ones(n)
    charge[10:30] = 0.0                                        # two stretches with the charge FET off
    charge[40:] = 0.0
    log, schedule = _log(n, charge=charge), _schedule((0.0, 8.0), (2.0, 2.0))
    use = refused_charge_use(log, schedule)
    # the enable of tick 10 holds for the request of tick 11: ticks 11 to 30 and 41 to 59
    assert use == {"request_from": "the job", "refused_s": pytest.approx(3.9), "stretches": 2,
                   "longest_stretch_s": pytest.approx(2.0), "longest_stretch_from_s": pytest.approx(1.1),
                   "first_time_s": pytest.approx(1.1), "peak_refused_a": 8.0, "peak_tick": 11,
                   "refused_charge_as": pytest.approx(0.9 * 8.0 + 1.1 * 2.0 + 1.9 * 2.0), "before_first_connection_s": 0.0}
    checked = _check(log, schedule).measured                    # the numbers of the check of the same log
    assert all(use[k] == checked[k] for k in ("refused_s", "longest_stretch_s", "peak_refused_a", "peak_tick",
                                              "refused_charge_as", "before_first_connection_s"))
    assert refused_charge_use(_log(n), schedule) is None        # nothing was refused: nothing to tell
    assert refused_charge_use(log, None) is None and refused_charge_use(log, _schedule((0.0, -8.0))) is None
    assert refused_charge_use(_log(n, charge=np.zeros(n), discharge=np.zeros(n)), schedule, starts_off=True) is None


# ----------------------------------------------------------------------------- the estimate
def test_the_estimate_is_a_capacitor_that_a_discharge_request_empties_and_a_closed_fet_levels():
    big = {"bus_capacitance_f": 1.0, "max_fet_voltage_v": 5.0}                 # 1 F: 10 A raise it by 1 V per tick
    n = 30
    charge = np.ones(n)
    charge[4:] = 0.0
    c = _check(_log(n, charge=charge), _schedule((0.0, 10.0), (0.8, 0.0)), big)             # refused in ticks 5, 6 and 7: 3 V
    assert c.verdict == PASS and c.measured["max_rise_v"] == pytest.approx(3.0) and c.measured["refused_s"] == pytest.approx(0.3)
    assert "on the declared capacitance that raises the terminals by at most 3 V above the pack" in c.reason
    assert c.reason.endswith("(limit 5 V across the open charge FET, 1e+06 uF at the terminals, not exceeded; request from the job)")
    # the voltage stays while nothing is asked, so a second refusal adds to it: 3 V, then 3 V more in ticks 15 to 17
    c = _check(_log(n, charge=charge), _schedule((0.0, 10.0), (0.8, 0.0), (1.5, 10.0), (1.8, 0.0)), big)
    assert c.verdict == FAIL and c.measured["first_over_tick"] == 17 and c.measured["refusal_began_tick"] == 15
    assert c.measured["time_to_limit_s"] == pytest.approx(0.2)                               # 2 V to go at 10 V/s
    # a discharge request in between takes the charge off again (never below zero), so the second refusal starts at zero
    c = _check(_log(n, charge=charge), _schedule((0.0, 10.0), (0.8, -20.0), (1.5, 10.0), (1.8, 0.0)), big)
    assert c.verdict == PASS and c.measured["max_rise_v"] == pytest.approx(3.0)
    # and so does the charge FET turning on again
    again = charge.copy()
    again[10:13] = 1.0
    c = _check(_log(n, charge=again), _schedule((0.0, 10.0), (0.8, 0.0), (1.5, 10.0), (1.8, 0.0)), big)
    assert c.verdict == PASS and c.measured["max_rise_v"] == pytest.approx(3.0)
    # exactly at the limit is not above it
    edge = _check(_log(n, charge=charge), _schedule((0.0, 10.0), (1.0, 0.0)), big)          # ticks 5 to 9: 5 V
    assert edge.verdict == PASS and edge.measured["max_rise_v"] == pytest.approx(5.0)


def test_without_a_requested_current_the_check_is_inconclusive():
    n = 10
    charge = np.zeros(n)
    c = refused_charge_check(_log(n, charge=charge), None, regeneration_limit(LIMIT), "REQ-A")
    assert (c.verdict, c.reason_code) == (INCONCLUSIVE, "MISSING_SIGNAL")
    assert c.reason == "the current the scenario asks of the pack on the tick grid (stimulus.request of the job)"
    c = refused_charge_check(_log(1, charge=[0.0]), _schedule((0.0, 5.0)), regeneration_limit(LIMIT), "REQ-A")
    assert (c.verdict, c.reason_code) == (INCONCLUSIVE, "MISSING_SIGNAL") and "one tick" in c.reason


# ----------------------------------------------------------------------------- the job and the judge
def _cl_spec(**pack) -> ScenarioSpec:
    spec = ScenarioSpec.load(CL_SCENARIO)
    spec.pack = {**spec.pack, **pack}
    return spec


def test_a_job_carries_the_declaration_of_its_scenario_checked_and_in_one_form(rs):
    def job(**pack):
        return scenario_to_job(_cl_spec(**pack), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=True)

    plain = job()
    assert "regeneration" not in plain["pack"]
    declared = job(regeneration={"bus_capacitance_f": 1e-3, "max_fet_voltage_v": 40})
    assert declared["pack"]["regeneration"] == {"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0}
    assert {k: v for k, v in declared["pack"].items() if k != "regeneration"} == plain["pack"]    # nothing else of the job changes
    assert {k: v for k, v in declared.items() if k != "pack"} == {k: v for k, v in plain.items() if k != "pack"}
    assert _errors("job/1/job.schema.json", declared) == [] and _errors("job/1/job.schema.json", plain) == []
    broken = json.loads(json.dumps(declared))
    broken["pack"]["regeneration"]["bus_voltage_v"] = 60.0
    assert _errors("job/1/job.schema.json", broken)
    with pytest.raises(ValueError, match=r"pack\.regeneration\.max_fet_voltage_v must be a voltage above 0"):
        job(regeneration={"bus_capacitance_f": 0.001, "max_fet_voltage_v": 0})
    both = job(regeneration=LIMIT, body_diode={"forward_voltage_v": 1.0, "max_power_w": 2.5})      # the two declarations together
    assert both["pack"]["regeneration"] == LIMIT and both["pack"]["body_diode"]["max_power_w"] == 2.5
    assert _errors("job/1/job.schema.json", both) == []


def test_the_conditions_of_a_run_hold_the_declaration_only_when_the_run_makes_it():
    pack = {"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": [0.5]}
    plain = tier_b_conditions(pack, {"mode": "plant"})
    assert regeneration_of(plain) is None and "regeneration" not in plain.to_dict()
    cond = tier_b_conditions({**pack, "regeneration": dict(LIMIT)}, {"mode": "plant"})
    assert regeneration_of(cond) == LIMIT and cond.to_dict()["regeneration"] == LIMIT
    assert cond.source["regeneration"] == "job.json pack.regeneration"
    unread = tier_b_conditions({**pack, "regeneration": {"bus_capacitance_f": 1000.0, "max_fet_voltage_v": 40.0}}, {"mode": "plant"})
    assert regeneration_of(unread) is None
    assert unread.not_declared["regeneration"].startswith("not read: regeneration.bus_capacitance_f")
    assert regeneration_of(None) is None


def _recorded_run(folder: Path, rs, **pack) -> ScenarioSpec:
    """A run folder made of the recorded run of SCN-COV-CL-301 (121 ticks: the scenario charges, over-voltage trips at
    tick 49 and turns the charge enable off, and the scenario goes on asking for the charge current to the end). The
    job of the folder declares ``pack``."""
    folder.mkdir(parents=True)
    for name in ("signals.csv", "plant.csv", "result.json"):
        shutil.copyfile(RECORDED / name, folder / name)
    spec = _cl_spec(**pack)
    job = scenario_to_job(spec, _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    (folder / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    return spec


def test_a_closed_loop_run_that_declares_a_source_that_regenerates_gets_the_check_after_every_other_check(rs, tmp_path):
    plain_spec = _recorded_run(tmp_path / "plain", rs)
    verdict_plain, plain, _ = judge_tier_b_full(plain_spec, rs, tmp_path / "plain")
    assert "CHK-REFUSED-CHARGE" not in [c.check_id for c in plain]                    # a run that declares none: as before

    spec = _recorded_run(tmp_path / "declared", rs, regeneration=LIMIT)
    assert _json(tmp_path / "declared" / "job.json")["pack"]["regeneration"] == LIMIT
    verdict, checks, _ = judge_tier_b_full(spec, rs, tmp_path / "declared")
    assert [c.to_dict() for c in checks[:-1]] == [c.to_dict() for c in plain]          # every other check is the same
    last = checks[-1]
    assert (last.check_id, last.verdict, last.reason_code) == ("CHK-REFUSED-CHARGE", FAIL, "REFUSED_CHARGE_OVER_VOLTAGE")
    assert verdict == FAIL and last.req_id == ",".join(spec.verifies)
    request = _json(tmp_path / "declared" / "job.json")["stimulus"]["request"]["i_a"][-1]
    m = last.measured
    # the charge enable is off from tick 49 on, so the requests of ticks 50 to 120 are refused
    assert m["refusal_began_tick"] == 50 and m["refused_s"] == pytest.approx(7.1) and m["peak_refused_a"] == pytest.approx(request)
    assert m["time_to_limit_s"] == pytest.approx(LIMIT["bus_capacitance_f"] * LIMIT["max_fet_voltage_v"] / request)

    # the same run with a capacitance that takes the whole refused charge within the limit
    held = {"bus_capacitance_f": 10.0, "max_fet_voltage_v": 40.0}
    spec = _recorded_run(tmp_path / "held", rs, regeneration=held)
    verdict, checks, _ = judge_tier_b_full(spec, rs, tmp_path / "held")
    last = checks[-1]
    assert (last.check_id, last.verdict, last.reason_code) == ("CHK-REFUSED-CHARGE", PASS, "OK") and verdict == verdict_plain
    assert last.measured["max_rise_v"] == pytest.approx(request * 7.1 / 10.0) and "not exceeded" in last.reason

    # with the body diode limit too: the two checks come last, in that order
    spec = _recorded_run(tmp_path / "both", rs, regeneration=held, body_diode={"forward_voltage_v": 1.0, "max_power_w": 2.5})
    _, checks, _ = judge_tier_b_full(spec, rs, tmp_path / "both")
    assert [c.check_id for c in checks[-2:]] == ["CHK-BODY-DIODE", "CHK-REFUSED-CHARGE"]
    assert [c.to_dict() for c in checks[:-2]] == [c.to_dict() for c in plain]


def test_a_run_with_separate_charge_and_discharge_paths_is_not_judged(rs, tmp_path):
    """Decided by the lead on 2026-11-29. With a path of its own for each direction every path has one FET, and the
    current a load returns comes back through the discharge path, which does not block it (a FET conducts both ways
    while it is on, and through its body diode in the reverse direction while it is off). The open charge FET refuses
    nothing, so a run that declares such paths gets no CHK-REFUSED-CHARGE, whatever it declares. Until then it was
    judged like a pack with one path."""
    plain_spec = _recorded_run(tmp_path / "plain", rs, fet_arrangement="parallel")
    _, plain, _ = judge_tier_b_full(plain_spec, rs, tmp_path / "plain")
    spec = _recorded_run(tmp_path / "separate", rs, regeneration=LIMIT, fet_arrangement="parallel")
    job = _json(tmp_path / "separate" / "job.json")
    assert job["pack"]["regeneration"] == LIMIT and job["pack"]["fet_arrangement"] == "parallel"   # the job keeps both
    assert _errors("job/1/job.schema.json", job) == []
    _, checks, _ = judge_tier_b_full(spec, rs, tmp_path / "separate")
    assert "CHK-REFUSED-CHARGE" not in [c.check_id for c in checks]
    assert [c.to_dict() for c in checks] == [c.to_dict() for c in plain]       # the checks of the run that declares none
    # the conditions hold the declaration, and the judge does not go by it
    cond = tier_b_conditions(job["pack"], job["stimulus"])
    assert regeneration_declared(cond) == LIMIT and regeneration_of(cond) is None and cond.to_dict()["regeneration"] == LIMIT
    # one path, declared as such or not declared at all: judged as before
    for name, arrangement in (("series", {"fet_arrangement": "series"}), ("unsaid", {})):
        one = _recorded_run(tmp_path / name, rs, regeneration=LIMIT, **arrangement)
        last = judge_tier_b_full(one, rs, tmp_path / name)[1][-1]
        assert (last.check_id, last.verdict, last.reason_code) == ("CHK-REFUSED-CHARGE", FAIL, "REFUSED_CHARGE_OVER_VOLTAGE"), name
        one_job = _json(tmp_path / name / "job.json")
        one_cond = tier_b_conditions(one_job["pack"], one_job["stimulus"])
        assert regeneration_of(one_cond) == regeneration_declared(one_cond) == LIMIT
    assert regeneration_declared(None) is None


def test_a_command_from_outside_the_pack_does_not_end_the_part_the_check_judges(rs, tmp_path):
    """Decided by the lead on 2026-12-05. The DUT is asked to shut down at tick 45, so the requirements are judged on
    the ticks before it; the charge FET goes off at tick 49 and the requests from tick 50 on are refused, after the
    command. Until then the check got the part before the command too and was PASS with nothing refused; it reads the
    whole run now, and the reasons say so."""
    alone = _recorded_run(tmp_path / "alone", rs, regeneration=LIMIT)
    reference = judge_tier_b_full(alone, rs, tmp_path / "alone")[1][-1]           # the same run without the command
    spec = _recorded_run(tmp_path / "told", rs, regeneration=LIMIT)
    give_command(tmp_path / "told", 45, "shutdown_request")
    verdict, checks, _ = judge_tier_b_full(spec, rs, tmp_path / "told")
    last = checks[-1]
    assert (last.check_id, last.verdict, last.reason_code) == ("CHK-REFUSED-CHARGE", FAIL, "REFUSED_CHARGE_OVER_VOLTAGE")
    assert verdict == FAIL and last.measured == reference.measured and last.measured["refusal_began_tick"] == 50
    assert last.reason == reference.reason + WHOLE_RUN.format(45)
    response = next(c for c in checks if c.check_id == "CHK-COMMAND-RESPONSE")
    assert response.reason.startswith("from tick 45 on") and response.verdict == INCONCLUSIVE
    assert response.reason.endswith("recorded, not judged; CHK-REFUSED-CHARGE judges the whole run, these ticks included")

    # with the body diode limit too: both are judged on the whole run, and the response names both
    both = _recorded_run(tmp_path / "both", rs, regeneration=LIMIT, body_diode={"forward_voltage_v": 1.0, "max_power_w": 2.5})
    give_command(tmp_path / "both", 45, "shutdown_request")
    checks = judge_tier_b_full(both, rs, tmp_path / "both")[1]
    assert [c.check_id for c in checks[-2:]] == ["CHK-BODY-DIODE", "CHK-REFUSED-CHARGE"]
    assert all(c.reason.endswith(WHOLE_RUN.format(45)) for c in checks[-2:])
    response = next(c for c in checks if c.check_id == "CHK-COMMAND-RESPONSE")
    assert response.reason.endswith("; CHK-BODY-DIODE and CHK-REFUSED-CHARGE judge the whole run, these ticks included")


def test_the_contracts_know_the_refused_charge_check():
    registry = yaml.safe_load((CONTRACTS / "check_registry.yaml").read_text(encoding="utf-8"))
    entry = registry["checks"]["CHK-REFUSED-CHARGE"]
    assert entry["status"] == "in force" and entry["tiers"] == ["B"] and entry["producers"] == ["ORC"]
    assert entry["sources"] == ["bms_core/oracle/refused_charge.py:refused_charge_check"]
    assert entry["reason_codes"] == {"OK": ["PASS"], "REFUSED_CHARGE_OVER_VOLTAGE": ["FAIL"], "MISSING_SIGNAL": ["INCONCLUSIVE"]}
    assert "REFUSED_CHARGE_OVER_VOLTAGE" in registry["reason_codes"]
    schema = _json(CONTRACTS / "job" / "1" / "job.schema.json")
    key = schema["$defs"]["pack"]["properties"]["regeneration"]
    assert key["required"] == ["bus_capacitance_f", "max_fet_voltage_v"] and key["additionalProperties"] is False
