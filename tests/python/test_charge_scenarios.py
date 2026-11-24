"""Charge scenarios from the settings of a charger, and the regeneration rule of load scenarios
(bms_core/scenarios.py, addition of 2026-11-24; docs/charger_model.md).

* ``charge_request`` and ``charger_settings`` make the request and the charger of a charge from numbers, and
  ``charge_scenario`` a closed-loop scenario with both; settings that give no charge are refused with a sentence;
* ``load_scenario`` makes the scenario it made before when the new keywords are left out, takes a charger for the
  charge part of a load profile, and with ``regeneration_within_load`` refuses a load that gives back more current
  than it draws;
* the scenario module and the judge read a charger declaration alike, without importing each other;
* a run without a charger whose request charges with more current than it discharges with gets one information line
  in its conditions, and no other run gets one.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import jsonschema
import pytest
import yaml

from bms_core.oracle.applicability import applicability_record, tier_b_conditions
from bms_core.oracle.charger import GROUP_VOLTAGE_MAX_V, charger_setting, regeneration_note
from bms_core.oracle.charger import regeneration_ratio as judged_ratio
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import (CHARGE_FAMILY, CHARGE_VARIANT, CHARGER_GROUP_VOLTAGE_MAX_V, LOAD_FAMILY, ScenarioSpec,
                                charge_request, charge_scenario, charger_settings, load_commands, load_request,
                                load_scenario, regeneration_ratio, stopped_at)
from bms_core.tier_b import scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
PACK = {"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.5}


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _stimulus(i_a, t=None, *, stop_time_s=20.0, **more) -> dict:
    return {"mode": "plant", "ts_s": 0.1, "stop_time_s": stop_time_s,
            "request": {"t": t if t is not None else [float(k) for k in range(len(i_a))], "i_a": list(i_a)}, **more}


# ----------------------------------------------------------------------------- the request and the charger of a charge
def test_the_request_of_a_charge():
    assert charge_request(current_a=4.0, stop_time_s=60.0, ts_s=0.1) == {"t": [0.0], "i_a": [4.0]}
    assert charge_request(current_a=4.0, stop_time_s=60.0, ts_s=0.1, start_s=5.0) == {"t": [0.0, 5.0], "i_a": [0.0, 4.0]}
    assert charge_request(current_a=4.0, stop_time_s=60.0, ts_s=0.1, start_s=5.0, end_s=40.0) == {
        "t": [0.0, 5.0, 40.0], "i_a": [0.0, 4.0, 0.0]}
    assert charge_request(current_a=2, stop_time_s=10, ts_s=0.1, end_s=3.04) == {"t": [0.0, 3.0], "i_a": [2.0, 0.0]}
    # an end at or after the end of the run changes nothing; times are whole ticks
    assert charge_request(current_a=4.0, stop_time_s=10.0, ts_s=0.1, end_s=10.0) == {"t": [0.0], "i_a": [4.0]}
    assert charge_request(current_a=1.2345678, stop_time_s=1.0, ts_s=0.1, start_s=0.26) == {"t": [0.0, 0.3], "i_a": [0.0, 1.234568]}


@pytest.mark.parametrize("settings, why", [
    ({"current_a": 0.0}, "must be above 0"),
    ({"current_a": -4.0}, "must be above 0"),
    ({"current_a": float("nan")}, "finite number"),
    ({"current_a": True}, "finite number"),
    ({"stop_time_s": 0.01}, "at least one tick"),
    ({"ts_s": 0.0}, "ts_s must be positive"),
    ({"start_s": -1.0}, "start_s must not be negative"),
    ({"start_s": 60.0}, "when the run of 60 s is over"),
    ({"start_s": 5.0, "end_s": 5.0}, "not after its start"),
    ({"start_s": 5.0, "end_s": 2.0}, "not after its start"),
    ({"end_s": float("inf")}, "finite number"),
])
def test_settings_that_give_no_charge_are_refused(settings, why):
    with pytest.raises(ValueError, match=why):
        charge_request(**{"current_a": 4.0, "stop_time_s": 60.0, "ts_s": 0.1, **settings})


def test_the_settings_of_a_charger():
    assert charger_settings(4.2) == {"group_voltage_v": 4.2}
    assert charger_settings(4, cutoff_a=0) == {"group_voltage_v": 4.0, "cutoff_a": 0.0}
    assert charger_settings(3.65, 0.5) == {"group_voltage_v": 3.65, "cutoff_a": 0.5}
    for volts, cutoff, why in ((0.0, None, "above 0"), (-4.2, None, "above 0"), (16.8, None, "one series group"),
                               (True, None, "finite number"), ("4.2", None, "finite number"), (float("nan"), None, "finite number"),
                               (4.2, -0.1, "must not be negative"), (4.2, False, "finite number")):
        with pytest.raises(ValueError, match=why):
            charger_settings(volts, cutoff)


def test_the_scenario_module_and_the_judge_read_a_charger_alike():
    """bms_core/scenarios.py (SCN) and bms_core/oracle/charger.py (ORC) do not import each other: the same limit and
    the same answer for the same declaration."""
    assert CHARGER_GROUP_VOLTAGE_MAX_V == GROUP_VOLTAGE_MAX_V
    cases = [(4.2, None), (4, 0), (10.0, 2.5), (0.001, 0.0), (0.0, None), (-1.0, None), (10.001, None), (16.8, None), (4.2, -1.0),
             (True, None), ("4.2", None), (float("nan"), None), (float("inf"), None), (4.2, float("nan")), (4.2, True)]
    seen = []
    for volts, cutoff in cases:
        raw = {"group_voltage_v": volts, **({} if cutoff is None else {"cutoff_a": cutoff})}
        answers = []
        for reader in (lambda: charger_settings(volts, cutoff), lambda: charger_setting(raw)):
            try:
                answers.append(reader())
            except ValueError:
                answers.append("refused")
        assert answers[0] == answers[1], (raw, answers)
        seen.append(answers[0])
    assert seen.count("refused") == 11 and seen[:4] == [{"group_voltage_v": 4.2}, {"group_voltage_v": 4.0, "cutoff_a": 0.0},
                                                        {"group_voltage_v": 10.0, "cutoff_a": 2.5},
                                                        {"group_voltage_v": 0.001, "cutoff_a": 0.0}]


# ----------------------------------------------------------------------------- the charge scenario
def test_a_charge_scenario_from_settings():
    spec = charge_scenario("SCN-CHARGE-CCCV-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", current_a=4.0, stop_time_s=600.0,
                           ts_s=0.1, group_voltage_v=4.2, cutoff_a=0.5, start_s=2.0, title="charge with a charger")
    assert (spec.id, spec.tier, spec.verifies, spec.expect) == ("SCN-CHARGE-CCCV-01", "B", ["REQ-COV-TRIP-01"], "no_trip")
    assert spec.generator == {"family": CHARGE_FAMILY, "variant": CHARGE_VARIANT, "seed": 0} == {"family": "CHARGE", "variant": "cc-cv", "seed": 0}
    assert spec.stimulus == {"mode": "plant", "stop_time_s": 600.0, "request": {"t": [0.0, 2.0], "i_a": [0.0, 4.0]},
                             "charger": {"group_voltage_v": 4.2, "cutoff_a": 0.5}}
    assert spec.pack == {} and spec.segments == [] and spec.title == "charge with a charger"
    # the record follows scenario/1, survives a round trip with its evidence key, and gives a job that follows job/1
    schema = _json(CONTRACTS / "scenario" / "1" / "scenario.schema.json")
    jsonschema.validators.validator_for(schema)(schema).validate(spec.to_dict())
    again = ScenarioSpec.from_dict(yaml.safe_load(yaml.safe_dump(spec.to_dict(), sort_keys=False)))
    assert again.sha256() == spec.sha256() and again.stimulus["charger"] == spec.stimulus["charger"]
    rs = load_requirement_set(M50T)
    job = scenario_to_job(spec, _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    jsonschema.validate(job, _json(CONTRACTS / "job" / "1" / "job.schema.json"))
    assert job["stimulus"]["charger"] == {"group_voltage_v": 4.2, "cutoff_a": 0.5} and job["pack"]["ns"] == 3
    # the charger is part of the scenario: another setting is another scenario
    other = charge_scenario("SCN-CHARGE-CCCV-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", current_a=4.0, stop_time_s=600.0,
                            ts_s=0.1, group_voltage_v=4.1, cutoff_a=0.5, start_s=2.0, title="charge with a charger")
    assert other.sha256() != spec.sha256()


def test_a_charge_scenario_tells_the_firmware_of_the_charger_only_when_asked():
    plain = charge_scenario("SCN-CHARGE-PLAIN-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", current_a=4.0,
                            stop_time_s=60.0, ts_s=0.1, group_voltage_v=4.2)
    assert "commands" not in plain.stimulus and "cutoff_a" not in plain.stimulus["charger"]
    commands = load_commands([{"t_s": 0.0, "command": "charger_present", "value": 1}], stop_time_s=60.0, ts_s=0.1)
    told = charge_scenario("SCN-CHARGE-TOLD-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", current_a=4.0,
                           stop_time_s=60.0, ts_s=0.1, group_voltage_v=4.2, commands=commands)
    assert told.stimulus["commands"] == {"t": [0.0], "values": {"charger_present": [1.0]}}
    assert list(told.stimulus) == ["mode", "stop_time_s", "request", "commands", "charger"]
    # a run that is ended on request keeps its charger
    assert stopped_at(told, 12.0).stimulus["charger"] == {"group_voltage_v": 4.2}


@pytest.mark.parametrize("change, why", [
    ({"scenario_id": "charge-1"}, "must be SCN-"),
    ({"verifies": []}, "at least one requirement"),
    ({"verifies": ["COV"]}, "at least one requirement"),
    ({"expect": "cycles"}, "expect must be one of"),
    ({"current_a": 0.0}, "must be above 0"),
    ({"group_voltage_v": 16.8}, "one series group"),
    ({"cutoff_a": -1.0}, "must not be negative"),
    ({"commands": {"t": [0.0]}}, "command schedule needs"),
])
def test_a_charge_scenario_that_cannot_be_made_is_refused(change, why):
    settings = {"scenario_id": "SCN-CHARGE-X-01", "verifies": ["REQ-COV-TRIP-01"], "expect": "no_trip", "current_a": 4.0,
                "stop_time_s": 60.0, "ts_s": 0.1, "group_voltage_v": 4.2, **change}
    with pytest.raises(ValueError, match=why):
        charge_scenario(settings.pop("scenario_id"), **settings)


# ----------------------------------------------------------------------------- load scenarios
def _load(request, **kw):
    return load_scenario("SCN-LOAD-X-01", verifies=["REQ-OCD-TRIP-01"], expect="no_trip", request=request, stop_time_s=20.0,
                         shape="square", **kw)


def test_a_load_scenario_is_made_as_before_without_the_new_keywords():
    request = load_request("square", level_a=-10.0, base_a=14.0, frequency_hz=0.5, stop_time_s=20.0, ts_s=0.1)
    spec = _load(request)
    assert spec.generator == {"family": LOAD_FAMILY, "variant": "square", "seed": 0}
    assert list(spec.stimulus) == ["mode", "stop_time_s", "request"] and "charger" not in spec.to_dict()["stimulus"]
    assert spec.stimulus["request"] == request            # a charge part above the load: made, as it always was
    assert _load(request, regeneration_within_load=False).sha256() == spec.sha256()
    commands = load_commands([{"t_s": 3.0, "command": "shutdown_request", "value": 1}], stop_time_s=20.0, ts_s=0.1)
    assert _load(request, commands=commands).stimulus["commands"] == {"t": [0.0, 3.0], "values": {"shutdown_request": [0.0, 1.0]}}
    with pytest.raises(ValueError, match="command schedule needs"):
        _load(request, commands={"t": [0.0]})


def test_a_load_scenario_takes_a_charger_for_its_charge_part():
    request = {"t": [0.0, 5.0, 10.0], "i_a": [-10.0, 0.0, 14.0]}
    spec = _load(request, charger=charger_settings(4.2, 0.5))
    assert spec.stimulus["charger"] == {"group_voltage_v": 4.2, "cutoff_a": 0.5} and spec.generator["family"] == LOAD_FAMILY
    assert _load(request, charger={"group_voltage_v": 4}).stimulus["charger"] == {"group_voltage_v": 4.0}
    for bad, why in (({"cutoff_a": 1.0}, "needs group_voltage_v"), ({"group_voltage_v": 4.2, "voltage_v": 16.8}, "needs group_voltage_v"),
                     (4.2, "needs group_voltage_v"), ({"group_voltage_v": 16.8}, "one series group")):
        with pytest.raises(ValueError, match=why):
            _load(request, charger=bad)


def test_the_share_a_load_gives_back():
    assert regeneration_ratio({"t": [0.0, 1.0], "i_a": [-10.0, 3.0]}) == pytest.approx(0.3)
    assert regeneration_ratio({"i_a": [-10.0, 0.0]}) is None and regeneration_ratio({"i_a": []}) is None
    assert regeneration_ratio({"i_a": [5.0]}) == math.inf and regeneration_ratio({"i_a": [-4.0, 4.0, -2.0, 8.0]}) == pytest.approx(2.0)
    # the judge counts the same way on the levels of a run
    for levels in ([-10.0, 3.0], [-10.0, 0.0], [5.0], [-4.0, 4.0, -2.0, 8.0], []):
        assert judged_ratio(levels) == regeneration_ratio({"i_a": levels}), levels


def test_a_load_that_gives_back_more_than_it_draws_is_refused_when_asked():
    within = {"t": [0.0, 5.0], "i_a": [-10.0, 10.0]}
    assert _load(within, regeneration_within_load=True).stimulus["request"] == within       # as much as it draws: made
    assert _load({"t": [0.0], "i_a": [-10.0]}, regeneration_within_load=True)                # no charge part: made
    with pytest.raises(ValueError) as e:
        _load({"t": [0.0, 5.0], "i_a": [-10.0, 14.0]}, regeneration_within_load=True)
    assert str(e.value) == ("the request charges with up to 14 A, more than the 10 A it draws: a load that regenerates returns "
                            "at most the current it draws. Lower the charge current to 10 A or less, or give the charge a charger")
    with pytest.raises(ValueError, match="never discharges: that is a charge, not a load that regenerates"):
        _load({"t": [0.0], "i_a": [8.0]}, regeneration_within_load=True)
    # with a charger the charge part is the charger's, not what the load gives back
    spec = _load({"t": [0.0, 5.0], "i_a": [-10.0, 14.0]}, regeneration_within_load=True, charger=charger_settings(4.2))
    assert spec.stimulus["charger"] == {"group_voltage_v": 4.2}


# ----------------------------------------------------------------------------- the information line of a run
def test_a_run_that_charges_with_more_than_its_load_draws_gets_one_information_line():
    cond = tier_b_conditions(PACK, _stimulus([-10.0, 14.0, -10.0]))
    assert cond.notes and len(cond.notes) == 1
    assert cond.notes[0].startswith("the request charges with up to 14 A and discharges with up to 10 A, and the run declares no charger")
    assert "ratio 1.4" in cond.notes[0] and cond.to_dict()["notes"] == cond.notes
    record = applicability_record({}, cond)
    assert record["conditions"]["notes"] == cond.notes and record["not_applicable"] == []


@pytest.mark.parametrize("stimulus, what", [
    (_stimulus([-10.0, 10.0]), "a load that gives back as much as it draws"),
    (_stimulus([-10.0, 3.0, 0.0]), "a load that gives back less"),
    (_stimulus([8.0]), "a charge without a load: a current source, as before"),
    (_stimulus([-10.0]), "a load that never charges"),
    (_stimulus([-10.0, 14.0], charger={"group_voltage_v": 4.2}), "the charge part is the current of a charger"),
    (_stimulus([-10.0, 14.0], t=[0.0, 25.0]), "the charge level starts after the run is over: never in force"),
    ({"mode": "synthetic", "ts_s": 0.1, "stop_time_s": 5.0}, "a synthetic run has no requested current"),
])
def test_no_other_run_gets_the_line(stimulus, what):
    cond = tier_b_conditions(PACK, stimulus)
    assert cond.notes is None and "notes" not in cond.to_dict(), what


def test_the_line_is_information_only():
    assert regeneration_note([-10.0, 14.0], None) and regeneration_note([-10.0, 14.0], {"group_voltage_v": 4.2}) is None
    assert regeneration_note(None, None) is None and regeneration_note([], None) is None
    assert regeneration_note([8.0], None) is None and regeneration_note([-10.0, 10.0], None) is None
    # nothing but the conditions changes: the dimensions the applicability compares are the same with and without it
    noted, plain = tier_b_conditions(PACK, _stimulus([-10.0, 14.0])), tier_b_conditions(PACK, _stimulus([-10.0, 10.0]))
    assert {k: v for k, v in noted.to_dict().items() if k not in ("notes", "current_a", "current_schedule")} == \
           {k: v for k, v in plain.to_dict().items() if k not in ("current_a", "current_schedule")}
