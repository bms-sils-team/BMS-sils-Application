"""The source of a run in pieces of the Python engine is changed while the run goes on (decision of the lead of
2026-11-24; bms_core/pyengine/loop.py, docs/live_run.md "Changing the source while the run goes on").

Pass criteria, set before the first run:

(a) a run in pieces whose source is changed by hand (a load, then nothing, then a charger, then a load again) writes
    signals.csv and plant.csv that are, byte for byte, those of the one-piece run of its recorded scenario
    (bms_core.scenarios.with_source_changes); the other logs and the facts of the chargers are the same too;
(b) the state goes on over a change: a channel that has tripped stays tripped over every change, a charge current is
    still refused by the open charge FET, and the charge a load took out of the pack stays out;
(c) a change is applied from the tick after the piece at whose end it was read and is answered with that tick; a
    request that cannot be applied is answered with a sentence and changes nothing, down to the bytes of the logs;
(d) (the page: tests/python/test_app_source_panel.py)

and: a run without a request is the run it was (no new key in its result); a job that declares a charger for a part
of the run charges with it there and with a current source outside; ``run_tier_b`` records a changed run as the
scenario of the run as it ran, also when Stop ends it, and running job.json of the run folder again gives its logs.

The requests are written at the end of a named piece (a wrapper around the pause of the engine), so every tick of a
change is known beforehand. The engine tests build shipped examples with MSVC x64 and are skipped without it.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import jsonschema
import pytest

from bms_core import dut_build as db
from bms_core.adapters.live import CHANGE_REQUEST, STOP_REQUEST, read_change_answers, request_change
from bms_core.pyengine import loop
from bms_core.pyengine.adapter import dut_dll_for_job
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import ScenarioSpec, load_request, load_scenario, with_source_changes
from bms_core.tier_b import optional_dut_entries, preflight_dut, run_tier_b, scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
SMBUS = ROOT / "dut" / "dut_gauge_host_smbus_example.json"     # the example with the command entry and the telemetry
PARAMS = ROOT / "dut" / "dut_params_v2.json"
RESULT_SCHEMA = json.loads((ROOT / "contracts" / "result_json" / "1" / "result.schema.json").read_text(encoding="utf-8"))
JOB_SCHEMA = json.loads((ROOT / "contracts" / "job" / "1" / "job.schema.json").read_text(encoding="utf-8"))
LOGS = ("signals.csv", "plant.csv", "commands.csv", "telemetry.csv", "report.csv")
LIVE = {"chunk_s": 1.0, "pace": 0.0}                          # pieces of 10 ticks, as fast as the PC simulates

HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
pytestmark = needs_msvc

NOTHING = {"kind": "none"}
CHARGER = {"kind": "charger", "current_a": 9.8, "group_voltage_v": 4.2, "tell_firmware": True}
LOAD_5A = {"kind": "load", "current_a": 5}


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8-sig"))


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


@pytest.fixture(scope="module")
def smbus_entries():
    """The optional entries of the gauge example, as the pre-flight of a run finds them."""
    return optional_dut_entries(preflight_dut(_json(SMBUS), params=_json(PARAMS)).host_build)


def _square(stop_time_s: float = 30.0, ts_s: float = 0.1) -> ScenarioSpec:
    return load_scenario("SCN-SOURCE-CHANGE-SQUARE-01", verifies=["REQ-OCD-TRIP-01"], expect="no_trip", shape="square",
                         request=load_request("square", level_a=-20.0, base_a=6.0, frequency_hz=0.25, stop_time_s=stop_time_s,
                                              ts_s=ts_s), stop_time_s=stop_time_s, title="square load")


def _write_job(spec: ScenarioSpec, folder: Path, rs, desc: Path = SMBUS, entries: dict | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    job = scenario_to_job(spec, _json(desc), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    job["dut"].update(entries or {})
    assert [e.message for e in jsonschema.Draft202012Validator(JOB_SCHEMA).iter_errors(job)] == []
    (folder / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    return folder / "job.json"


@pytest.fixture
def at_the_end_of_a_piece(monkeypatch):
    """Lets a test put files into the run folder at the end of the piece that ends at a given time: ``plan`` maps that
    time to a change ({"source": ...}), to raw bytes for change.request, or to "stop". The engine looks for a stop and
    then for a change right after its pause, so what is written here is what it finds at that piece."""
    plan: dict = {}
    seq = [0]
    original = loop._Live.piece

    def piece(self, rows, t_end, may_stop):
        for at, what in plan.items():
            if abs(t_end - at) < 1e-9:
                folder = self.path.parent
                if what == "stop":
                    (folder / STOP_REQUEST).write_text("", encoding="ascii")
                elif isinstance(what, bytes):
                    (folder / CHANGE_REQUEST).write_bytes(what)
                else:
                    seq[0] += 1
                    request_change(folder, seq[0], what)
        return original(self, rows, t_end, may_stop)

    monkeypatch.setattr(loop._Live, "piece", piece)
    return plan


def _run(job_file: Path, folder: Path, live: dict | None = None) -> dict:
    dll, problem = dut_dll_for_job(_json(job_file))
    assert problem is None, problem
    res = loop.run_job_file(job_file, folder, dll, live=live)
    assert res["engine_status"] == "ok", res.get("error")
    jsonschema.validate(res, RESULT_SCHEMA)
    return res


def _rows(folder: Path, name: str = "signals.csv") -> list:
    with (folder / name).open(newline="") as fh:
        return list(csv.DictReader(fh))


def _same_logs(a: Path, b: Path) -> list:
    names = [n for n in LOGS if (a / n).is_file() or (b / n).is_file()]
    assert {"signals.csv", "plant.csv"} <= set(names)
    return [n for n in names if not ((a / n).is_file() and (b / n).is_file() and (a / n).read_bytes() == (b / n).read_bytes())]


# ----------------------------------------------------------------------------- (a) and (c): the run and its scenario
def test_a_changed_run_gives_the_logs_of_its_recorded_scenario_in_one_piece(tmp_path, rs, smbus_entries, at_the_end_of_a_piece):
    spec = _square()
    pieces, whole = tmp_path / "pieces", tmp_path / "whole"
    at_the_end_of_a_piece.update({6.0: {"source": NOTHING}, 12.0: {"source": CHARGER},
                                  15.0: {"source": {**CHARGER, "group_voltage_v": 16.8}},      # refused: the voltage of a pack
                                  20.0: {"source": LOAD_5A}})
    res = _run(_write_job(spec, pieces, rs, entries=smbus_entries), pieces, live=LIVE)
    # (c) each change holds from the tick after the piece at whose end it was written, and is answered with that tick
    changes = res["live"]["changes"]
    assert [(c["seq"], c["tick"], c["t_s"], c["source"]["kind"]) for c in changes] == [
        (1, 61, 6.1, "none"), (2, 121, 12.1, "charger"), (4, 201, 20.1, "load")]
    answers = read_change_answers(pieces)
    assert [(a["seq"], a["accepted"], a["tick"]) for a in answers] == [(1, True, 61), (2, True, 121), (3, False, 151), (4, True, 201)]
    assert answers[1]["source"] == {"kind": "charger", "current_a": 9.8, "group_voltage_v": 4.2, "tell_firmware": True}
    assert "voltage of one series group" in answers[2]["reason"] and "source" not in answers[2]
    plant = {round(float(r["t"]), 3): float(r["i_cmd_a"]) for r in _rows(pieces, "plant.csv")}
    assert (plant[6.0], plant[6.1]) == (6.0, 0.0)                      # the request of the scenario up to tick 60, nothing from 61
    assert (plant[12.0], plant[12.1]) == (0.0, 9.8) and (plant[20.0], plant[20.1]) == (9.8, -5.0)
    assert plant[15.0] == plant[15.1] == 9.8                           # the refused request changed nothing
    commands = {round(float(r["t"]), 3): float(r["cmd_charger_present"]) for r in _rows(pieces, "commands.csv")}
    assert (commands[12.0], commands[12.1], commands[20.0], commands[20.1]) == (0.0, 1.0, 1.0, 0.0)
    # (a) the scenario of the run as it ran, in one piece: the same bytes in every log
    ran = with_source_changes(spec, changes, rs.ts_s)
    assert ran.stimulus["charger"] == [{"group_voltage_v": 4.2, "from_s": 12.05, "until_s": 20.05}]
    assert ran.stimulus["commands"] == {"t": [0.0, 12.05, 20.05], "values": {"charger_present": [0.0, 1.0, 0.0]}}
    again = _run(_write_job(ran, whole, rs, entries=smbus_entries), whole)
    assert _same_logs(pieces, whole) == []
    assert "live" not in again and again["ticks"] == res["ticks"] == 301
    # the facts of the charger that was there from tick 121 to tick 200 are those of the one-piece run
    assert res["kernel"]["charger"] == again["kernel"]["charger"]
    (one,) = res["kernel"]["charger"]["chargers"]
    assert (one["from_s"], one["until_s"], sum(one["ticks"].values())) == (12.1, 20.1, 80)


def test_a_run_in_pieces_without_a_request_is_the_run_it_was(tmp_path, rs, smbus_entries):
    spec = _square()
    pieces, whole = tmp_path / "pieces", tmp_path / "whole"
    res = _run(_write_job(spec, pieces, rs, entries=smbus_entries), pieces, live=LIVE)
    one = _run(_write_job(spec, whole, rs, entries=smbus_entries), whole)
    assert _same_logs(pieces, whole) == []
    assert set(res["live"]) == {"chunk_s", "pace", "pieces", "stop_time_requested_s", "stopped_on_request"}
    assert "charger" not in res["kernel"] and "charger" not in one["kernel"]
    assert not (pieces / "change.applied").exists() and read_change_answers(pieces) == []


@pytest.mark.parametrize("request_bytes, why", [
    (b'{"seq": 1, "source": {"kind": "load", "current_a": 0}}', "current_a must be above 0"),
    (b'{"seq": 1, "source": {"kind": "motor"}}', "a source is a map with a kind"),
    (b'{"seq": 1}', "a source is a map with a kind"),
    (b'{"seq": 0, "source": {"kind": "none"}}', "a whole number seq above 0"),
    (b'{"source": {"kind": "none"}}', "a whole number seq above 0"),
    (b'{"seq": 1, "source": {"kind": "none"}, "mode": "plant"}', "the request names mode"),
    (b'not json at all', "a whole number seq above 0"),
    (b'[1, 2, 3]', "a whole number seq above 0"),
])
def test_a_request_that_cannot_be_applied_is_answered_with_a_sentence_and_changes_nothing(
        tmp_path, rs, smbus_entries, at_the_end_of_a_piece, request_bytes, why):
    spec = _square(12.0)
    plain, asked = tmp_path / "plain", tmp_path / "asked"
    before = _run(_write_job(spec, plain, rs, entries=smbus_entries), plain, live=LIVE)
    at_the_end_of_a_piece[4.0] = request_bytes
    res = _run(_write_job(spec, asked, rs, entries=smbus_entries), asked, live=LIVE)
    (answer,) = read_change_answers(asked)
    assert answer["accepted"] is False and why in answer["reason"] and (answer["tick"], answer["t_s"]) == (41, 4.1)
    assert _same_logs(plain, asked) == []                           # nothing changed, down to the bytes
    assert res["live"] == before["live"] and "changes" not in res["live"]


def test_what_a_run_cannot_take_is_refused_by_the_run(tmp_path, rs, at_the_end_of_a_piece):
    """The firmware of the native example has no command entry, so it cannot be told of a charger; a pack that declares
    a source that does not stop by itself cannot get a charger; a run in the mode synthetic has no source."""
    quiet = {**CHARGER, "tell_firmware": False}
    spec = _square(8.0)
    folder = tmp_path / "native"
    at_the_end_of_a_piece.update({2.0: {"source": CHARGER}, 3.0: {"source": quiet}})
    res = _run(_write_job(spec, folder, rs, desc=NATIVE), folder, live=LIVE)
    told, untold = read_change_answers(folder)
    assert not told["accepted"] and "has no command entry" in told["reason"] and "without tell_firmware" in told["reason"]
    assert untold["accepted"] and [c["seq"] for c in res["live"]["changes"]] == [2]
    assert not (folder / "commands.csv").exists() and res["kernel"]["charger"]["chargers"][0]["from_s"] == 3.1
    # a source that does not stop by itself and a charger, which does, are not in one run
    regenerating = ScenarioSpec.from_dict(spec.to_dict())
    regenerating.pack = {"regeneration": {"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0}}
    folder = tmp_path / "regenerating"
    at_the_end_of_a_piece.clear()
    at_the_end_of_a_piece.update({2.0: {"source": quiet}, 4.0: {"source": NOTHING}})
    res = _run(_write_job(regenerating, folder, rs, desc=NATIVE), folder, live=LIVE)
    refused, nothing = read_change_answers(folder)
    assert not refused["accepted"] and "pack.regeneration" in refused["reason"]
    assert nothing["accepted"] and [c["source"] for c in res["live"]["changes"]] == [NOTHING]
    assert "charger" not in res["kernel"]                           # no charger was ever there
    synthetic = ScenarioSpec.from_dict(spec.to_dict())
    synthetic.stimulus = {"mode": "synthetic", "stop_time_s": 6.0,
                          "synthetic": {"t": [0.0], "vmax": [3.7], "vmin": [3.7], "i": [0.0], "temp": [25.0]}}
    folder = tmp_path / "synthetic"
    at_the_end_of_a_piece.clear()
    at_the_end_of_a_piece[2.0] = {"source": NOTHING}
    res = _run(_write_job(synthetic, folder, rs, desc=NATIVE), folder, live=LIVE)
    (answer,) = read_change_answers(folder)
    assert not answer["accepted"] and "mode synthetic" in answer["reason"] and "changes" not in res["live"]


# ----------------------------------------------------------------------------- (b) the state goes on over a change
def test_a_tripped_channel_stays_tripped_and_the_charge_taken_out_stays_out(tmp_path, rs, at_the_end_of_a_piece):
    """A full pack is charged by a current source until over-voltage opens the charge FET (4.9 s). Then, by hand:
    nothing at 20 s, a load of 5 A at 30 s, a charger at 45 s. The recovery level of the channel (4.1 V) is never
    reached, so the trip of the firmware must hold through all three changes."""
    spec = load_scenario("SCN-SOURCE-CHANGE-COV-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", shape="constant",
                         request={"t": [0.0], "i_a": [10.0]}, stop_time_s=60.0)
    spec.pack = {"ns": 3, "np": 4, "initial_soc": 0.985, "temperature_c": 25.0}
    folder = tmp_path / "run"
    at_the_end_of_a_piece.update({20.0: {"source": NOTHING}, 30.0: {"source": LOAD_5A},
                                  45.0: {"source": {"kind": "charger", "current_a": 5, "group_voltage_v": 4.15}}})
    res = _run(_write_job(spec, folder, rs, desc=NATIVE), folder, live=LIVE)
    assert [c["tick"] for c in res["live"]["changes"]] == [201, 301, 451]
    rows = _rows(folder)
    tripped = [k for k, r in enumerate(rows) if r["trip_cov"] == "1"]
    assert tripped and tripped[0] < 100 and tripped == list(range(tripped[0], len(rows)))      # from its trip to the end
    assert all(r["charge_enable"] == "0" for r in rows[tripped[0]:])
    current = [float(r["pack_current_a"]) for r in rows]
    assert current[200] == current[201] == 0.0                      # refused before the change, nothing asked after it
    assert current[301] == current[450] == -5.0                     # the discharge FET is on: the load draws
    assert all(c == 0.0 for c in current[451:])                     # the charger is refused by the open charge FET
    assert res["kernel"]["charger"]["chargers"][0]["ticks"] == {"current_limited": 0, "voltage_limited": 0, "stopped": 0,
                                                                "charge_fet_off": 150}
    # the pack: no state is set back. Over a change that asks for the same current the voltage goes on; the 0.021 Ah the
    # load took out stay out (the voltage at rest after the load is below the one before it and does not come back)
    volts = [float(r["max_group_voltage_v"]) for r in rows]
    assert abs(volts[201] - volts[200]) < 1e-4
    before_the_load, after_the_load, at_the_end = volts[300], volts[460], volts[-1]
    assert 0.002 < before_the_load - at_the_end < 0.020 and abs(at_the_end - after_the_load) < 0.003


def test_the_gauge_of_the_firmware_counts_on_over_a_change(tmp_path, rs, smbus_entries, at_the_end_of_a_piece):
    """The state of charge the virtual gauge reports (whole percent) is a state of the firmware DLL: it falls while the
    load draws 20 A (0.33 Ah a minute, 1.7 % of this pack), holds while nothing is connected, and is never set back to
    its first value by a change."""
    spec = load_scenario("SCN-SOURCE-CHANGE-GAUGE-01", verifies=["REQ-OCD-TRIP-01"], expect="no_trip", shape="constant",
                         request={"t": [0.0], "i_a": [-20.0]}, stop_time_s=150.0)
    folder = tmp_path / "run"
    at_the_end_of_a_piece.update({60.0: {"source": NOTHING}, 90.0: {"source": {"kind": "load", "current_a": 20}}})
    res = _run(_write_job(spec, folder, rs, entries=smbus_entries), folder, live={"chunk_s": 2.0, "pace": 0.0})
    assert [c["tick"] for c in res["live"]["changes"]] == [601, 901]
    soc = [float(r["fw_soc_pct"]) for r in _rows(folder, "telemetry.csv")]
    assert soc[600] < soc[0]                                        # the first minute of the load
    assert soc[601] == soc[600] == soc[900]                         # nothing connected: it holds, and is not the first value
    assert soc[-1] < soc[900]                                       # the load again: it goes on from where it was
    assert all(b <= a for a, b in zip(soc, soc[1:]))                # and never up in a run that never charges


# ----------------------------------------------------------------------------- a declared charger for a part of the run
def test_a_charger_for_a_part_of_the_run_charges_there_and_a_current_source_outside(tmp_path, rs):
    """One job, in one piece: 8 A are asked for from the start, and a charger is there from 5 s to 10 s. Its voltage is
    10 mV per group below what the 8 A need at 5 s (read from the run without it). Outside its time the pack takes the
    8 A as they are; inside, the charger gives less than 8 A and more than nothing."""
    spec = load_scenario("SCN-CHARGER-WINDOW-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", shape="constant",
                         request={"t": [0.0], "i_a": [8.0]}, stop_time_s=15.0)
    spec.pack = {"ns": 3, "np": 4, "initial_soc": 0.5, "temperature_c": 25.0}
    plain = tmp_path / "plain"
    _run(_write_job(spec, plain, rs, desc=NATIVE), plain)
    needed = float(_rows(plain)[50]["max_group_voltage_v"])           # all cells are equal: every group has this voltage
    setting = round(needed - 0.010, 6)
    spec.stimulus["charger"] = {"group_voltage_v": setting, "from_s": 5.0, "until_s": 10.0}
    folder = tmp_path / "run"
    res = _run(_write_job(spec, folder, rs, desc=NATIVE), folder)
    assert _json(folder / "job.json")["stimulus"]["charger"] == [{"group_voltage_v": setting, "from_s": 5.0, "until_s": 10.0}]
    rows = _rows(folder)
    current = [float(r["pack_current_a"]) for r in rows]
    assert all(c == 8.0 for c in current[:50]) and all(c == 8.0 for c in current[100:])
    assert all(0.0 < c < 8.0 for c in current[50:100])
    assert all(abs(float(r["max_group_voltage_v"]) - setting) < 2e-3 for r in rows[50:100])       # it holds its voltage
    assert [r["t"] for r in _rows(plain)[:50]] == [r["t"] for r in rows[:50]]
    assert (plain / "signals.csv").read_bytes().split(b"\n")[:51] == (folder / "signals.csv").read_bytes().split(b"\n")[:51]
    (one,) = res["kernel"]["charger"]["chargers"]
    assert (one["from_s"], one["until_s"]) == (5.0, 10.0) and sum(one["ticks"].values()) == 50
    assert one["ticks"]["current_limited"] == 0 and one["ticks"]["voltage_limited"] == 50 and one["first_voltage_limited_s"] == 5.0


# ----------------------------------------------------------------------------- the record of a changed run
@pytest.fixture
def engine_in_this_process(monkeypatch):
    """run_tier_b starts the Python engine in a child process; here it runs in this one, so that the pause of the
    engine is the one a test can write its requests at."""
    import bms_core.pyengine.adapter as adapter

    original = adapter.run_job_python
    monkeypatch.setattr(adapter, "run_job_python", lambda *a, **kw: original(*a, **{**kw, "in_process": True}))


@pytest.mark.parametrize("stop_at", [None, 20.0], ids=["to its end", "ended with Stop"])
def test_run_tier_b_records_a_changed_run_as_the_scenario_of_the_run_as_it_ran(tmp_path, rs, at_the_end_of_a_piece,
                                                                               engine_in_this_process, stop_at):
    spec = load_scenario("SCN-SOURCE-CHANGE-RECORD-01", verifies=["REQ-OCD-TRIP-01", "REQ-COV-TRIP-01"], expect="no_trip",
                         shape="constant", request={"t": [0.0], "i_a": [-20.0]}, stop_time_s=40.0, title="constant load")
    at_the_end_of_a_piece.update({6.0: {"source": NOTHING}, 12.0: {"source": CHARGER}})
    if stop_at is not None:
        at_the_end_of_a_piece[stop_at] = "stop"
    out = tmp_path / "RUN-CHANGED"
    rec = run_tier_b(spec, rs, _json(SMBUS), _json(PARAMS), out_dir=out, coverage=False, adapter="python", live=LIVE)
    assert rec["engine"]["engine_status"] == "ok", rec["engine"].get("error")
    # the record says which changes were made by hand, and its scenario is the one that holds them
    changes = rec["engine"]["live"]["changes"]
    assert [(c["tick"], c["source"]["kind"]) for c in changes] == [(61, "none"), (121, "charger")]
    assert rec["scenario"]["title"] == "constant load, source changed by hand"
    stimulus = rec["scenario"]["stimulus"]
    end = 40.0 if stop_at is None else stop_at
    assert stimulus["stop_time_s"] == end and stimulus["request"] == {"t": [0.0, 6.05, 12.05], "i_a": [-20.0, 0.0, 9.8]}
    assert stimulus["charger"] == [{"group_voltage_v": 4.2, "from_s": 12.05}]
    assert stimulus["commands"] == {"t": [0.0, 12.05], "values": {"charger_present": [0.0, 1.0]}}
    assert rec["engine"]["live"]["stopped_on_request"] is (stop_at is not None) and rec["engine"]["stop_time_s"] == end
    job = _json(out / "job.json")
    assert job["stimulus"] == stimulus and rec["scenario"]["sha256"] != spec.sha256()
    # it is judged as that scenario: the conditions hold its chargers, and the command the charger gave ends the judged
    # part there, as for every scenario with a command
    conditions = rec["results"]["applicability"]["conditions"]
    assert conditions["charger"] == [{"group_voltage_v": 4.2, "from_s": 12.05}]
    checks = {c["check_id"]: c for c in rec["results"]["checks"]}
    assert "CHK-SCENARIO" not in checks and "CHK-ENGINE" not in checks
    assert checks["CHK-COMMAND-RESPONSE"]["verdict"] == "INCONCLUSIVE"
    # job.json of the run folder, run again in one piece, gives the logs of the changed run
    again = tmp_path / "again"
    again.mkdir()
    (again / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    _run(again / "job.json", again)
    assert _same_logs(out, again) == []
