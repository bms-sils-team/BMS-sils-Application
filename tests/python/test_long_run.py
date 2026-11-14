"""Long runs in the host runner (bms_core/long_run.py): days of simulated time with every tick executed.

Decision of the team lead of 2026-11-13: a slow situation (a pack that its own board drains for days) is run with the
real firmware tick by tick; the log is sparse and nothing is judged. Expectations:

* a profile is checked before anything runs: unknown keys, values out of range and a log that would not fit are
  refused with one sentence;
* the pack is a quasi-static calculation from the tables of the stage: open-circuit voltage at the state of charge of
  each group plus the cell current times the ohmic resistance; the charge of every tick is counted;
* one tick of the loop is: the commands, the pack current (the request through the FET permissions of the tick
  before, minus the board current while the firmware holds its supply), the voltages, the calls into the DUT;
* the tick stepper gives the DUT exactly what run_sequence gives it and reads exactly what run_sequence reads;
* the log has one row per logging period and every tick around an event; an event is a change of an output of the
  firmware or of a command; log.max_rows and log.max_events bound the two files and the record says what was left out;
* a group that reaches an end of the cell table keeps its voltage, and the run says so (events pack_empty and
  pack_full); the record names the validity map of the stage, that no gate was applied and the range of the state of
  charge the run covered;
* a run in a process of its own gives the same files as a run in the calling process; a DUT that raises, does not
  return or ends its process ends the run with a DUT problem that names the tick and its inputs, and the files hold
  what was logged up to there; what that process prints is kept in a file whose size is bounded;
* the command line makes the run folder LONG-<day>-<n>, prints what happened and that nothing is judged, and returns
  0, or 3 for a DUT problem;
* the example of the gauge IC + host MCU pack lets its supply go at the tick the example's own scenario shows.

Builds need MSVC x64 (found with vswhere or BMS_VCVARS64); without it those tests are skipped, the others run.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

import bms_core.long_run as lr
from bms_core import dut_build as db
from bms_core.cli import EXIT_DUT, EXIT_OK, EXIT_USAGE, main
from bms_core.dut_build import COMMAND_NAMES, DUT_INTERFACE, DUT_RUNTIME, TELEMETRY_NAMES, build_dut
from bms_core.generator_b import load_stage_plant
from bms_core.harness_a import DutConfig, DutDll, run_sequence
from bms_core.harness_a.dll_runner import (CHANNELS_V2, COMMAND_COLUMNS, COMMAND_DEFAULTS, DEFAULT_DLL_V2, REPORT_COLUMNS,
                                           TELEMETRY_COLUMNS, TickStepper)
from bms_core.long_run import (BASE_COLUMNS, EVENT_COLUMNS, EVENTS_NAME, LOG_NAME, RECORD_NAME, BlackBox, QuasiStaticPack,
                               check_profile, load_profile, new_long_dir, plan, read_events, run_long, run_long_isolated, span)
from bms_core.safety_vocab import find_forbidden

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "dut" / "examples" / "gauge_host_smbus"
EXAMPLE_SOURCES = ("firmware/gauge_drv.c", "firmware/host_app.c", "sim/sim_board.c", "sim/sim_command.c", "sim/sim_entry.c",
                   "sim/sim_report.c", "sim/sim_telemetry.c", "sim/virtual_gauge.c")
EXAMPLE_PROFILE = EXAMPLE / "long_runs" / "LONG-EXAMPLE-IDLE-PACK-01.yaml"
TEAM_OK = ROOT / "tests" / "fixtures" / "team_fw" / "ok"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
PARAMS_V2 = ROOT / "dut" / "dut_params_v2.json"
HAVE_MSVC = db.find_vcvars()[0] is not None
TS = 0.1
NONE = -1.0e30                                   # BMS_DUT_V2_TLM_NONE / _RPT_NONE: a slot the firmware has no value for
HOLD, FW_STATUS = TELEMETRY_NAMES.index("supply_hold"), TELEMETRY_NAMES.index("status")
SHUTDOWN = COMMAND_NAMES.index("shutdown_request")
BODY_MARK = "    ChannelConfig cfg[BMS_DUT_V2_CHANNELS];\n    float x[BMS_DUT_V2_CHANNELS];\n"
#: statements a DUT runs when max_group_voltage_v > 4.3 V, with the reason code and words of the DUT problem they give
RUNTIME = {"crash": ("", "*(volatile int *)0 = 1;", DUT_INTERFACE, "access violation"),
           "exit0": ("#include <stdlib.h>\n", "exit(0);", DUT_RUNTIME, "ended the process that ran it"),
           "abort": ("#include <stdlib.h>\n", "abort();", DUT_RUNTIME, "ended the process that ran it"),
           "hang": ("", "volatile int spin = 1; while (spin) { }", DUT_RUNTIME, "did not return within")}


def raw_profile(**over) -> dict:
    raw = {"id": "LONG-TEST-01", "pack": {"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": 0.5}, "duration_s": 10.0}
    raw.update(over)
    return raw


def profile(**over):
    return check_profile(raw_profile(**over))


def rows_of(folder: Path) -> list:
    with open(Path(folder) / LOG_NAME, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture(scope="module")
def config() -> DutConfig:
    p = json.loads(PARAMS_V2.read_text(encoding="utf-8"))
    return DutConfig.from_flat(p["thresholds"], p["delays"])


@pytest.fixture(scope="module")
def reference_dll(tmp_path_factory) -> Path:
    """The shipped v2 example DLL when it is built, else the example built from dut/examples/protection_v2."""
    if DEFAULT_DLL_V2.exists():
        return DEFAULT_DLL_V2
    if not HAVE_MSVC:
        pytest.skip("the v2 example DLL is not built and MSVC x64 was not found")
    r = build_dut([ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"], [ROOT / "dut" / "interface"],
                  tmp_path_factory.mktemp("example_v2"))
    assert r.ok, r.reason
    return r.dll


@pytest.fixture(scope="module")
def example_dll(tmp_path_factory) -> Path:
    """The gauge IC + host MCU example with SMBus (command, telemetry and report entries, internal state)."""
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    r = build_dut([EXAMPLE / s for s in EXAMPLE_SOURCES], [EXAMPLE / "firmware", EXAMPLE / "sim"],
                  tmp_path_factory.mktemp("gauge_host_smbus"))
    assert r.ok, r.reason
    return r.dll


def _team_with(root: Path, name: str, include: str, statement: str, above_v: float) -> Path:
    """The ok team firmware with one statement that runs when max_group_voltage_v is above ``above_v``, built."""
    team = root / name
    shutil.copytree(TEAM_OK, team)
    src = team / "Core" / "Src" / "team_bms_protect.c"
    text = src.read_text(encoding="utf-8")
    assert "#include <stddef.h>\n" in text and BODY_MARK in text
    text = text.replace("#include <stddef.h>\n", "#include <stddef.h>\n" + include, 1)
    text = text.replace(BODY_MARK, BODY_MARK + f"    if (max_group_voltage_v > {above_v:.1f}f) {{ {statement} }}\n", 1)
    src.write_text(text, encoding="utf-8")
    res = build_dut([src], [team / "Core" / "Inc"], root / f"{name}_build")
    assert res.ok, res.reason
    return res.dll


@pytest.fixture(scope="module")
def runtime_dlls(tmp_path_factory) -> dict:
    """The ok team firmware with one statement that runs when max_group_voltage_v > 4.3 V (as an Error_Handler would),
    and one copy that prints a line in every tick ("chatty")."""
    if not (HAVE_MSVC and TEAM_OK.is_dir()):
        pytest.skip("MSVC x64 or the team firmware fixture missing")
    root = tmp_path_factory.mktemp("long_run_runtime")
    out = {name: _team_with(root, name, include, statement, 4.3) for name, (include, statement, _code, _words) in RUNTIME.items()}
    out["chatty"] = _team_with(root, "chatty", "#include <stdio.h>\n", 'printf("%s\\n", "a line of forty characters from the DUT");', 0.0)
    return out


# ============================================================================================ small parts
def test_time_spans_are_written_with_days_when_there_are_some():
    assert span(0) == "00:00:00.0" and span(3661.5) == "01:01:01.5" and span(121.9) == "00:02:01.9"
    assert span(2 * 86400 + 3 * 3600 + 4 * 60 + 5.6) == "2 d 03:04:05.6" and span(86400) == "1 d 00:00:00.0"


def test_the_texts_of_a_long_run_use_no_forbidden_word():
    assert find_forbidden(lr.NOT_JUDGED + " " + lr.MODEL_STATEMENT) == []
    assert "not the simscape pack" in lr.MODEL_STATEMENT.lower() and "no verdict" in lr.NOT_JUDGED


def test_a_long_run_folder_gets_the_next_number_of_the_day(tmp_path):
    day = datetime.now().strftime("%Y%m%d")
    first, second = new_long_dir(tmp_path), new_long_dir(tmp_path)
    assert (first.name, second.name) == (f"LONG-{day}-0001", f"LONG-{day}-0002") and first.is_dir() and not any(first.iterdir())
    (tmp_path / "_obsolete" / f"LONG-{day}-0007").mkdir(parents=True)             # a moved folder keeps its number
    (tmp_path / f"RUN-{day}-0042").mkdir()                                        # a judged run is another series
    assert new_long_dir(tmp_path).name == f"LONG-{day}-0008"
    assert new_long_dir(tmp_path, "20250101").name == "LONG-20250101-0001"


# ============================================================================================ the profile
def test_a_profile_gets_its_defaults():
    p = profile()
    assert (p.id, p.ns, p.np, p.cell_stage, p.initial_soc, p.temperature_c) == ("LONG-TEST-01", 3, 4, "S5", [0.5] * 3, 25.0)
    assert p.current == [(0.0, 0.0)] and p.board_current_a == 0.0 and p.commands == [] and p.stop is None
    assert (p.log_period_s, p.event_window_s, p.max_rows, p.max_events) == (60.0, 5.0, 500000, 100000)
    assert p.source == raw_profile() and len(p.sha256()) == 64 and p.sha256() == profile().sha256()
    assert profile(title="x").sha256() != p.sha256()
    q = profile(pack={"ns": 2, "np": 1, "initial_soc": [0.2, 0.3], "temperature_c": 10},
                current={"t": [0, 5.0], "i_a": [-1, 2.5]}, board_current_a=0.04,
                commands={"t": [0.0, 3.0], "values": {"shutdown_request": [0, 1], "heartbeat": [1, 1]}},
                log={"period_s": 1.0, "event_window_s": 0.0, "max_rows": 50, "max_events": 5},
                stop={"signal": "fw_supply_hold", "equals": 0})
    assert q.initial_soc == [0.2, 0.3] and q.temperature_c == 10.0 and q.current == [(0.0, -1.0), (5.0, 2.5)]
    assert q.commands == [(0.0, {"shutdown_request": 0.0, "heartbeat": 1.0}), (3.0, {"shutdown_request": 1.0, "heartbeat": 1.0})]
    assert (q.log_period_s, q.event_window_s, q.max_rows, q.max_events) == (1.0, 0.0, 50, 5)
    assert q.stop == {"signal": "fw_supply_hold", "equals": 0.0, "after_s": 0.0}
    from bms_core.generator_b import default_stage
    assert q.cell_stage == default_stage()                                         # the shipped stage when none is named
    assert profile(pack={"ns": 1, "np": 1, "initial_soc": 0.5, "cell_stage": "s0"}).cell_stage == "S0"     # the datasheet baseline


@pytest.mark.parametrize("change, words", [
    ({"id": ""}, "needs an id"),
    ({"colour": "red"}, "unknown key(s) in the profile: colour"),
    ({"pack": None}, "needs a pack section"),
    ({"pack": {"ns": 3, "np": 4, "initial_soc": 0.5, "cells": 12}}, "unknown key(s) in pack: cells"),
    ({"pack": {"ns": 0, "np": 4, "initial_soc": 0.5}}, "whole numbers from 1 on"),
    ({"pack": {"ns": 3, "np": True, "initial_soc": 0.5}}, "whole numbers from 1 on"),
    ({"pack": {"ns": 3, "np": 4, "initial_soc": [0.5, 0.5]}}, "one number or 3 numbers"),
    ({"pack": {"ns": 3, "np": 4, "initial_soc": 1.2}}, "pack.initial_soc must lie in 0.0 .. 1.0"),
    ({"pack": {"ns": 3, "np": 4}}, "pack.initial_soc must be a number"),
    ({"pack": {"ns": 3, "np": 4, "initial_soc": 0.5, "temperature_c": 120}}, "pack.temperature_c must lie in"),
    ({"pack": {"ns": 3, "np": 4, "initial_soc": 0.5, "cell_stage": "S9"}}, "pack.cell_stage 'S9' has no cell tables (the stages are S0, S1"),
    ({"duration_s": None}, "duration_s must be a number"),
    ({"duration_s": -1}, "duration_s must be at least 0.0"),
    ({"duration_s": float("inf")}, "duration_s must be a number"),
    ({"current": {"t": [0, 0], "i_a": [1, 2]}}, "current.t must be ascending"),
    ({"current": {"t": [0, 1], "i_a": [1]}}, "one number per breakpoint of t (2)"),
    ({"current": {"t": [], "i_a": []}}, "current needs a list of times"),
    ({"current": {"t": [0], "i_a": [1], "unit": "A"}}, "current has the keys t and i_a"),
    ({"board_current_a": -0.1}, "board_current_a must be at least 0.0"),
    ({"commands": {"t": [0], "values": {"warp_drive": [1]}}}, "'warp_drive', which is no command"),
    ({"commands": {"t": [0], "values": {}}}, "commands needs a list 't' and a map 'values'"),
    ({"commands": {"t": [0, 1], "values": {"heartbeat": [1]}}}, "commands.values.heartbeat needs one number per breakpoint"),
    ({"log": {"every": 1}}, "log has the keys"),
    ({"log": {"max_rows": 0}}, "log.max_rows must be at least 1.0"),
    ({"stop": {"signal": "soc", "equals": 0}}, "stop needs a signal"),
    ({"stop": {"signal": "fw_supply_hold"}}, "stop.equals must be a number"),
])
def test_a_profile_that_cannot_be_run_is_refused_with_one_sentence(change, words):
    with pytest.raises(ValueError) as e:
        profile(**change)
    assert words in str(e.value), str(e.value)


def test_a_profile_file_is_read_and_a_broken_one_is_refused(tmp_path):
    with pytest.raises(ValueError, match="cannot be read"):
        load_profile(tmp_path / "missing.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("id: [unclosed", encoding="utf-8")
    with pytest.raises(ValueError, match="cannot be read"):
        load_profile(bad)
    bad.write_text("- a list\n", encoding="utf-8")
    with pytest.raises(ValueError, match="a long-run profile is a map"):
        load_profile(bad)


def test_the_shipped_example_profile_is_valid_and_says_what_it_is():
    p = load_profile(EXAMPLE_PROFILE)
    assert (p.id, p.ns, p.np, p.cell_stage, p.initial_soc) == ("LONG-EXAMPLE-IDLE-PACK-01", 3, 4, "S5", [0.05] * 3)
    assert p.board_current_a == 0.04 and p.current == [(0.0, 0.0)] and p.duration_s == 3 * 86400
    assert p.stop == {"signal": "fw_supply_hold", "equals": 0.0, "after_s": 3600.0}
    assert plan(p, TS) == {"ticks": 2592001, "log_every": 600, "window": 50, "periodic_rows": 4321, "event_rows": 495679}
    text = EXAMPLE_PROFILE.read_text(encoding="utf-8")
    assert "Nothing is judged" in text and "not the Simscape pack" in text and find_forbidden(text) == []


def test_a_log_that_would_not_fit_is_refused_before_the_run():
    p = profile(duration_s=10 * 86400, log={"period_s": 0.1})
    with pytest.raises(ValueError) as e:
        plan(p, TS)
    assert "8640001 rows" in str(e.value) and "log.max_rows (500000)" in str(e.value)
    assert plan(profile(duration_s=6.5, log={"period_s": 1.0}), TS)["periodic_rows"] == 8           # 0, 10 .. 60 and the last tick
    assert plan(profile(duration_s=6.0, log={"period_s": 1.0}), TS)["periodic_rows"] == 7
    with pytest.raises(ValueError, match="tick period"):
        plan(profile(), 0.0)


# ============================================================================================ the pack
def test_the_pack_follows_the_tables_of_the_stage():
    plant = load_stage_plant("S5", temperature_c=25.0)
    bp, ocv, r0 = np.asarray(plant.soc_bp), np.asarray(plant.ocv_v), np.asarray(plant.r0_ohm)
    for soc in (0.0, bp[3], 0.5 * (bp[3] + bp[4]), 0.4321, bp[-2], 1.0):
        pack = QuasiStaticPack(3, 4, "S5", [soc] * 3, 25.0)
        rest = float(np.interp(soc, bp, ocv))
        assert pack.voltages(0.0) == pytest.approx((rest, rest), abs=1e-12)
        loaded = rest + (-8.0 / 4) * float(np.interp(soc, bp, r0))                 # 8 A discharge: 2 A per cell
        assert pack.voltages(-8.0) == pytest.approx((loaded, loaded), abs=1e-12)
    pack = QuasiStaticPack(3, 4, "S5", [0.30, 0.50, 0.40], 25.0)                   # unequal groups: highest and lowest
    assert pack.voltages(0.0) == pytest.approx((float(np.interp(0.5, bp, ocv)), float(np.interp(0.3, bp, ocv))), abs=1e-12)
    assert pack.cell_capacity_ah == plant.capacity_ah and pack.stage == "S5"


def test_the_pack_counts_charge_and_stays_between_empty_and_full():
    pack = QuasiStaticPack(3, 4, "S5", [0.5, 0.5, 0.5], 25.0)
    per_second = 1.0 / (3600.0 * pack.cell_capacity_ah * 4)
    pack.advance(-0.04, 0.1)
    assert pack.soc == pytest.approx([0.5 - 0.004 * per_second] * 3, abs=1e-15)
    for _ in range(1000):
        pack.advance(+19.44, 0.1)                                                  # about 1C for 100 s
    assert pack.soc[0] == pytest.approx(0.5 - 0.004 * per_second + 1944.0 * per_second, abs=1e-12)
    low, high = QuasiStaticPack(1, 1, "S5", [0.0001], 25.0), QuasiStaticPack(1, 1, "S5", [0.9999], 25.0)
    low.advance(-100.0, 3600.0)
    high.advance(+100.0, 3600.0)
    assert low.soc == [0.0] and high.soc == [1.0]
    plant = load_stage_plant("S5", temperature_c=25.0)
    assert low.voltages(0.0)[0] == pytest.approx(float(plant.ocv_v[0])) and high.voltages(0.0)[0] == pytest.approx(float(plant.ocv_v[-1]))
    warm = load_stage_plant("S5", temperature_c=45.0)                              # the tables of the pack's temperature
    expected = float(np.interp(0.5, warm.soc_bp, warm.ocv_v)) - 5.0 * float(np.interp(0.5, warm.soc_bp, warm.r0_ohm))
    assert QuasiStaticPack(1, 1, "S5", [0.5], 45.0).voltages(-5.0)[0] == pytest.approx(expected, abs=1e-12)


def test_the_black_box_is_read_by_another_reader(tmp_path):
    box = BlackBox(tmp_path / "state.bin", create=True)
    reader = BlackBox(tmp_path / "state.bin")
    assert (tmp_path / "state.bin").stat().st_size == BlackBox.LAYOUT.size == 48
    assert reader.read()["state"] == BlackBox.BETWEEN and reader.read()["tick"] == 0
    box.enter_reset()
    assert reader.read()["state"] == BlackBox.IN_RESET and math.isnan(reader.read()["pack_current_a"])
    box.enter(8640000, 4.1, 2.6995, -0.04, 25.0)
    assert reader.read() == {"state": BlackBox.IN_TICK, "tick": 8640000, "max_group_voltage_v": 4.1,
                             "min_group_voltage_v": 2.6995, "pack_current_a": -0.04, "temperature_c": 25.0}
    box.leave()
    assert reader.read()["state"] == BlackBox.BETWEEN and reader.read()["tick"] == 8640000      # the last tick stays readable
    reader.close()
    box.close()
    with pytest.raises((OSError, ValueError)):
        BlackBox(tmp_path / "no_such_file.bin")


# ============================================================================================ the loop (a stand-in for the DUT)
class Fake:
    """Stands in for the tick stepper: ``behave(k, vmax, vmin, current, temperature, commands)`` gives the outputs of
    tick k as a dict with any of status, ce, de, mask, telemetry, report; it may raise as a call into a DUT does."""

    def __init__(self, behave, *, command=False, telemetry=False, report=False):
        self.behave, self.has_command, self.has_telemetry, self.has_report = behave, command, telemetry, report
        self.commands = list(COMMAND_DEFAULTS)
        self.status, self.charge_enable, self.discharge_enable, self.fault_mask = 0, 1, 1, 0
        self.calls, self._telemetry, self._report = [], None, None

    def set_commands(self, values):
        self.commands = [float(v) for v in values]

    def step(self, vmax, vmin, current, temperature):
        k = len(self.calls)
        self.calls.append((vmax, vmin, current, temperature, list(self.commands)))
        out = self.behave(k, vmax, vmin, current, temperature, self.commands) or {}
        self.status, self.charge_enable = out.get("status", 0), out.get("ce", 1)
        self.discharge_enable, self.fault_mask = out.get("de", 1), out.get("mask", 0)
        self._telemetry = tuple(out.get("telemetry", [NONE] * len(TELEMETRY_COLUMNS))) if self.has_telemetry else None
        self._report = tuple(out.get("report", [NONE] * len(REPORT_COLUMNS))) if self.has_report else None
        return self.status

    def raw_telemetry(self):
        return self._telemetry

    def raw_report(self):
        return self._report


def run_fake(monkeypatch, tmp_path, behave, raw: dict, **entries):
    fake = Fake(behave, **entries)
    monkeypatch.setattr(lr, "TickStepper", lambda dll, config: fake)
    record = run_long(check_profile(raw), None, None, tmp_path, ts_s=TS)
    assert json.loads((tmp_path / RECORD_NAME).read_text(encoding="utf-8")) == record
    return fake, record


def telemetry(hold, status=0.0):
    values = [NONE] * len(TELEMETRY_COLUMNS)
    values[HOLD], values[FW_STATUS], values[0] = hold, status, float("nan")       # a NaN slot is a missing value too
    return values


def test_the_request_passes_the_fets_of_the_tick_before_and_the_board_draws_its_current(monkeypatch, tmp_path):
    raw = raw_profile(duration_s=3.0, current={"t": [0.0], "i_a": [-4.0]}, board_current_a=0.5, log={"period_s": 0.1})
    fake, record = run_fake(monkeypatch, tmp_path, lambda k, *a: {"de": 0 if k >= 10 else 1}, raw)
    rows = rows_of(tmp_path)
    assert [int(r["tick"]) for r in rows] == list(range(31)) and record["run"]["ticks"] == 31
    # the discharge FET opens in tick 10: the request still flows in tick 10 and is blocked from tick 11 on
    assert [float(r["pack_current_a"]) for r in rows] == [-4.5] * 11 + [-0.5] * 20
    assert [r["discharge_enable"] for r in rows] == ["1"] * 10 + ["0"] * 21
    # the DUT was given the voltages of the tables at the state of charge and the current of each tick
    plant = load_stage_plant("S5", temperature_c=25.0)
    per_tick = TS / (3600.0 * plant.capacity_ah * 4)
    soc = 0.5
    for k, (vmax, vmin, current, temperature, _commands) in enumerate(fake.calls):
        expected = float(np.interp(soc, plant.soc_bp, plant.ocv_v)) + current / 4 * float(np.interp(soc, plant.soc_bp, plant.r0_ohm))
        assert vmax == vmin == pytest.approx(expected, abs=1e-12) and temperature == 25.0, k
        assert float(rows[k]["soc_min"]) == pytest.approx(soc, abs=1e-8) and float(rows[k]["min_group_voltage_v"]) == pytest.approx(vmin, abs=1e-6)
        soc += current * per_tick
    assert record["pack_model"]["final_soc"] == pytest.approx([soc] * 3, abs=1e-8)
    assert [e["signal"] for e in read_events(tmp_path / EVENTS_NAME)] == ["discharge_enable"]
    assert record["events"]["first"]["discharge_enable"] | {"after": ""} == {
        "t": 1.0, "tick": 10, "after": "", "from": "1", "to": "0", "min_group_voltage_v": pytest.approx(float(rows[10]["min_group_voltage_v"])),
        "pack_current_a": -4.5, "soc_min": pytest.approx(float(rows[10]["soc_min"]))}


def test_a_charge_request_passes_the_charge_fet_and_a_blocked_request_is_zero(monkeypatch, tmp_path):
    raw = raw_profile(duration_s=2.0, current={"t": [0.0, 1.0], "i_a": [2.0, -3.0]}, log={"period_s": 0.1})
    _fake, _record = run_fake(monkeypatch, tmp_path / "a", lambda k, *a: {"ce": 0 if k >= 5 else 1, "de": 0 if k >= 15 else 1}, raw)
    currents = [r["pack_current_a"] for r in rows_of(tmp_path / "a")]
    # charge until the tick after the charge FET opened; the discharge of 1.0 s on until the tick after its FET opened
    assert currents == ["2.000000"] * 6 + ["0.000000"] * 4 + ["-3.000000"] * 6 + ["0.000000"] * 5
    # nothing is requested before the first breakpoint, and a breakpoint between two ticks holds from the next tick
    raw = raw_profile(duration_s=1.0, current={"t": [0.25, 0.7], "i_a": [-4.0, 1.5]}, log={"period_s": 0.1})
    run_fake(monkeypatch, tmp_path / "b", lambda k, *a: {}, raw)
    assert [float(r["pack_current_a"]) for r in rows_of(tmp_path / "b")] == [0.0] * 3 + [-4.0] * 4 + [1.5] * 4


def test_the_board_draws_nothing_once_the_firmware_lets_its_supply_go(monkeypatch, tmp_path):
    raw = raw_profile(duration_s=4.0, board_current_a=0.04, log={"period_s": 0.1})
    _fake, record = run_fake(monkeypatch, tmp_path, lambda k, *a: {"telemetry": telemetry(1.0 if k < 20 else 0.0, 0.0 if k < 20 else 32.0)},
                             raw, telemetry=True)
    rows = rows_of(tmp_path)
    assert [float(r["pack_current_a"]) for r in rows] == [-0.04] * 21 + [0.0] * 20
    assert float(rows[40]["soc_min"]) == float(rows[21]["soc_min"]) < float(rows[20]["soc_min"])      # the charge stays
    assert rows[0]["fw_supply_hold"] == "1" and rows[20]["fw_supply_hold"] == "0" and rows[0]["fw_max_group_voltage_v"] == "nan"
    events = read_events(tmp_path / EVENTS_NAME)
    assert [(e["tick"], e["signal"], e["from"], e["to"]) for e in events] == [(20, "fw_supply_hold", "1", "0"), (20, "fw_status", "0", "32")]
    assert record["events"]["by_signal"] == {"fw_status": 1, "fw_supply_hold": 1} and record["events"]["count"] == 2
    assert "After 00:00:02.0 the supply-hold pin of the firmware went from 1 to 0" in " ".join(record["summary"])
    assert list(rows[0]) == list(BASE_COLUMNS) + list(TELEMETRY_COLUMNS) + ["logged_for_event"]


def test_the_log_has_the_logging_period_and_every_tick_around_an_event(monkeypatch, tmp_path):
    raw = raw_profile(duration_s=6.0, log={"period_s": 1.0, "event_window_s": 0.3})
    _fake, record = run_fake(monkeypatch, tmp_path / "one", lambda k, *a: {"ce": 0 if k >= 25 else 1}, raw)
    rows = rows_of(tmp_path / "one")
    assert [int(r["tick"]) for r in rows] == [0, 10, 20, 22, 23, 24, 25, 26, 27, 28, 30, 40, 50, 60]
    assert [r["logged_for_event"] for r in rows] == ["0"] * 3 + ["1"] * 7 + ["0"] * 4
    assert record["log"] | {"max_rows": 0} == {"period_s": 1.0, "event_window_s": 0.3, "max_rows": 0, "rows": 14,
                                               "rows_for_events": 7, "event_rows_dropped": False}
    # a second event inside the window moves its end; ticks that the period logs anyway are not written twice
    _fake, record = run_fake(monkeypatch, tmp_path / "two", lambda k, *a: {"ce": 0 if k >= 25 else 1, "mask": 4 if k >= 28 else 0}, raw)
    rows = rows_of(tmp_path / "two")
    assert [int(r["tick"]) for r in rows] == [0, 10, 20, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 40, 50, 60]
    assert [r["logged_for_event"] for r in rows] == ["0"] * 3 + ["1"] * 8 + ["0"] + ["1"] + ["0"] * 3
    assert [(e["tick"], e["signal"]) for e in read_events(tmp_path / "two" / EVENTS_NAME)] == [(25, "charge_enable"), (28, "fault_mask")]
    # without a window only the event tick is added
    raw = raw_profile(duration_s=6.0, log={"period_s": 1.0, "event_window_s": 0.0})
    _fake, _record = run_fake(monkeypatch, tmp_path / "none", lambda k, *a: {"ce": 0 if k >= 25 else 1}, raw)
    assert [int(r["tick"]) for r in rows_of(tmp_path / "none")] == [0, 10, 20, 25, 30, 40, 50, 60]


def test_a_firmware_that_chatters_cannot_fill_the_disk(monkeypatch, tmp_path):
    raw = raw_profile(duration_s=10.0, log={"period_s": 5.0, "event_window_s": 0.2, "max_rows": 10, "max_events": 7})
    _fake, record = run_fake(monkeypatch, tmp_path, lambda k, *a: {"ce": k % 2, "status": -1 if k >= 60 else 0}, raw)
    rows, events = rows_of(tmp_path), read_events(tmp_path / EVENTS_NAME)
    assert len(rows) == 10 and [int(r["tick"]) for r in rows] == [0, 1, 2, 3, 4, 5, 6, 7, 50, 100]
    assert len(events) == 7 and [e["tick"] for e in events] == [1, 2, 3, 4, 5, 6, 7]
    assert record["events"] | {"first": 0} == {"count": 101, "listed": 7, "max_events": 7, "first": 0,
                                               "by_signal": {"charge_enable": 100, "status": 1}}
    assert record["events"]["first"]["status"]["tick"] == 60                      # a first change is kept beyond the list
    assert record["log"]["rows"] == 10 and record["log"]["rows_for_events"] == 7 and record["log"]["event_rows_dropped"] is True


def test_a_stop_rule_ends_the_run_after_its_time(monkeypatch, tmp_path):
    raw = raw_profile(duration_s=100.0, log={"period_s": 1.0, "event_window_s": 0.0},
                      stop={"signal": "charge_enable", "equals": 0, "after_s": 0.5})
    fake, record = run_fake(monkeypatch, tmp_path / "a", lambda k, *a: {"ce": 0 if k >= 12 else 1}, raw)
    assert len(fake.calls) == 18 and record["run"]["ticks"] == 18 and record["run"]["end"] == "stop_rule"
    assert record["run"]["stopped_by"] == {"signal": "charge_enable", "equals": 0.0, "at_tick": 12, "after_s": 0.5}
    assert record["run"]["simulated_s"] == 1.7 and record["run"]["planned_s"] == 100.0 and record["dut_problem"] is None
    assert [int(r["tick"]) for r in rows_of(tmp_path / "a")] == [0, 10, 12, 17]                       # the last tick is logged
    # a rule that already holds in the first tick, and one that never holds
    raw["stop"] = {"signal": "discharge_enable", "equals": 1}
    fake, record = run_fake(monkeypatch, tmp_path / "b", lambda k, *a: {}, raw)
    assert len(fake.calls) == 1 and record["run"]["stopped_by"]["at_tick"] == 0
    raw["stop"], raw["duration_s"] = {"signal": "fw_supply_hold", "equals": 0}, 2.0
    fake, record = run_fake(monkeypatch, tmp_path / "c", lambda k, *a: {}, raw)                       # no telemetry: no value
    assert len(fake.calls) == 21 and record["run"]["end"] == "duration" and record["run"]["stopped_by"] is None
    assert record["summary"][1] == "No output of the firmware changed during the run."


def test_a_group_at_the_end_of_the_cell_table_keeps_its_voltage_and_the_run_says_so(monkeypatch, tmp_path):
    plant = load_stage_plant("S5", temperature_c=25.0)
    raw = raw_profile(pack={"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": [0.0002, 0.5, 0.5]}, duration_s=2.0,
                      current={"t": [0.0], "i_a": [-40.0]}, log={"period_s": 0.1})
    fake, record = run_fake(monkeypatch, tmp_path / "empty", lambda k, *a: {}, raw)
    rows = rows_of(tmp_path / "empty")
    # 40 A take 5.7e-5 of the state of charge per tick: the lowest group starts tick 4 empty and stays there
    assert [float(r["soc_min"]) > 0.0 for r in rows[:5]] == [True] * 4 + [False] and {r["soc_min"] for r in rows[4:]} == {"0.00000000"}
    held = float(plant.ocv_v[0]) - 10.0 * float(plant.r0_ohm[0])
    assert all(c[1] == pytest.approx(held, abs=1e-12) for c in fake.calls[4:]) and fake.calls[3][1] > held
    events = read_events(tmp_path / "empty" / EVENTS_NAME)
    assert [(e["tick"], e["signal"], e["from"], e["to"]) for e in events] == [(4, "pack_empty", "0", "1")]
    assert record["summary"][1].startswith("After 00:00:00.4 the lowest group of the pack model was empty (state of charge 0 %); "
                                           "from there on its voltage is held at the end of the cell table")
    assert record["summary"][2] == "No output of the firmware changed during the run."            # the mark is no output
    model = record["pack_model"]
    assert model["soc_range"] == [0.0, 0.5] and model["final_soc"][0] == 0.0 and model["final_soc"][1] < 0.5
    assert model["stage_validity"].startswith("validity map (strict-per-bin v2): SOC [0.30, 0.40]")
    assert model["validity_gate"] == lr.NO_VALIDITY_GATE and find_forbidden(lr.NO_VALIDITY_GATE + " ".join(lr.PACK_MARKS.values())) == []
    # a charge fills the highest group; the mark can end the run
    raw = raw_profile(pack={"ns": 2, "np": 4, "cell_stage": "S5", "initial_soc": [0.5, 0.9999]}, duration_s=60.0,
                      current={"t": [0.0], "i_a": [40.0]}, log={"period_s": 0.1}, stop={"signal": "pack_full", "equals": 1, "after_s": 0.3})
    fake, record = run_fake(monkeypatch, tmp_path / "full", lambda k, *a: {}, raw)
    events = read_events(tmp_path / "full" / EVENTS_NAME)
    assert [(e["tick"], e["signal"], e["from"], e["to"]) for e in events] == [(2, "pack_full", "0", "1")]
    assert len(fake.calls) == 6 and record["run"]["stopped_by"] == {"signal": "pack_full", "equals": 1.0, "at_tick": 2, "after_s": 0.3}
    assert "the highest group of the pack model was full (state of charge 100 %)" in record["summary"][1]
    assert fake.calls[5][0] == pytest.approx(float(plant.ocv_v[-1]) + 10.0 * float(plant.r0_ohm[-1]), abs=1e-12)
    assert record["pack_model"]["soc_range"][1] == 1.0
    # a pack that starts empty and is charged: its first mark is the end of "empty", and no sentence claims it became empty
    raw = raw_profile(pack={"ns": 1, "np": 4, "cell_stage": "S5", "initial_soc": 0.0}, duration_s=1.0,
                      current={"t": [0.0], "i_a": [40.0]}, log={"period_s": 0.1})
    _fake, record = run_fake(monkeypatch, tmp_path / "from_empty", lambda k, *a: {}, raw)
    assert [(e["tick"], e["from"], e["to"]) for e in read_events(tmp_path / "from_empty" / EVENTS_NAME)] == [(1, "1", "0")]
    assert record["summary"][1:] == ["No output of the firmware changed during the run."]


def test_commands_reach_a_dut_with_the_entry_and_their_changes_are_events(monkeypatch, tmp_path):
    raw = raw_profile(duration_s=5.0, log={"period_s": 1.0, "event_window_s": 0.1},
                      commands={"t": [0.0, 3.0], "values": {"shutdown_request": [0, 1]}})
    fake, record = run_fake(monkeypatch, tmp_path / "with", lambda k, *a: {}, raw, command=True)
    assert [c[4][SHUTDOWN] for c in fake.calls] == [0.0] * 30 + [1.0] * 21
    others = [v for i, v in enumerate(fake.calls[40][4]) if i != SHUTDOWN]
    assert all((a != a and b != b) or a == b for a, b in zip(others, [v for i, v in enumerate(COMMAND_DEFAULTS) if i != SHUTDOWN]))
    events = read_events(tmp_path / "with" / EVENTS_NAME)
    assert [(e["tick"], e["signal"], e["from"], e["to"]) for e in events] == [(30, "cmd_shutdown_request", "0", "1")]
    rows = rows_of(tmp_path / "with")
    assert [int(r["tick"]) for r in rows] == [0, 10, 20, 29, 30, 31, 40, 50]
    assert [r["cmd_shutdown_request"] for r in rows] == ["0"] * 4 + ["1"] * 4 and set(COMMAND_COLUMNS) <= set(rows[0])
    assert record["run"]["commands"] == "given" and record["dut"]["entries"] == {"command": True, "telemetry": False, "report": False}
    # a DUT without the entry is given nothing, and the record says so
    fake, record = run_fake(monkeypatch, tmp_path / "without", lambda k, *a: {}, raw)
    assert record["run"]["commands"] == "not_given" and read_events(tmp_path / "without" / EVENTS_NAME) == []
    assert "no command was given" in record["summary"][-1] and not set(COMMAND_COLUMNS) & set(rows_of(tmp_path / "without")[0])
    raw.pop("commands")
    assert run_fake(monkeypatch, tmp_path / "plain", lambda k, *a: {}, raw, command=True)[1]["run"]["commands"] == "none"


def test_a_call_into_the_dut_that_raises_ends_the_run_with_a_dut_problem(monkeypatch, tmp_path):
    def behave(k, *a):
        if k == 12:
            raise OSError("exception: access violation writing 0x0000000000000000")
        return {}
    raw = raw_profile(duration_s=60.0, current={"t": [0.0], "i_a": [-2.0]}, log={"period_s": 1.0, "event_window_s": 0.3})
    fake, record = run_fake(monkeypatch, tmp_path, behave, raw)
    assert len(fake.calls) == 13 and record["run"]["ticks"] == 12 and record["run"]["end"] == "dut_problem"
    assert record["run"]["simulated"] == "00:00:01.1" and record["run"]["stopped_by"] is None
    problem = record["dut_problem"]
    assert problem["reason_code"] == DUT_INTERFACE and "access violation" in problem["reason"] and "in tick 12, after 00:00:01.2" in problem["reason"]
    assert problem["detail"] | {"min_group_voltage_v": 0, "max_group_voltage_v": 0} == {
        "exception": "OSError", "tick": 12, "t": 1.2, "pack_current_a": -2.0, "temperature_c": 25.0,
        "min_group_voltage_v": 0, "max_group_voltage_v": 0}
    assert problem["detail"]["min_group_voltage_v"] == pytest.approx(fake.calls[12][1], abs=1e-6)
    assert [int(r["tick"]) for r in rows_of(tmp_path)] == [0, 10, 11]                                 # the tick before it is kept
    assert record["summary"][-1].startswith("The run ended with a DUT problem (DUT_INTERFACE): the call into the DUT raised OSError")
    assert record["judged"] is False and record["note"] == lr.NOT_JUDGED and record["pack_model"]["kind"] == "quasi_static"


# ============================================================================================ the tick stepper
def _inputs(n: int, seed: int) -> np.ndarray:
    """Tick inputs that trip and recover every channel, with a few invalid samples."""
    rng = np.random.default_rng(seed)
    t = np.arange(n)
    vmax = 3.9 + 0.5 * np.sin(t / 37.0) + 0.01 * rng.standard_normal(n)
    vmin = vmax - 0.2 - 1.3 * (np.sin(t / 53.0) > 0.6)
    current = 30.0 * np.sin(t / 29.0) + rng.standard_normal(n)
    temperature = 25.0 + 45.0 * np.sin(t / 211.0)
    out = np.column_stack([vmax, vmin, current, temperature])
    out[rng.integers(0, n, 6), rng.integers(0, 4, 6)] = np.nan
    return out


def _same(a, b) -> bool:
    return np.array_equal(np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64), equal_nan=True)


def test_the_tick_stepper_runs_a_dut_as_run_sequence_does(reference_dll, config):
    dll = DutDll(reference_dll)
    inputs = _inputs(1500, seed=7)
    log = run_sequence(dll, config, inputs, ts_s=TS)
    assert {int(v) for v in log["fault_mask"]} - {0} and -1 in log["status"]       # the inputs trip channels and hit the fail-safe
    stepper = TickStepper(dll, config)
    assert (stepper.has_command, stepper.has_telemetry, stepper.has_report) == (False, False, False)
    assert stepper.telemetry_values() is None and stepper.report_values() is None and stepper.raw_telemetry() is None
    for k, row in enumerate(inputs):
        status = stepper.step(*row)
        assert (status, stepper.charge_enable, stepper.discharge_enable, stepper.fault_mask) == \
            (log["status"][k], log["charge_enable"][k], log["discharge_enable"][k], log["fault_mask"][k]), k
        assert stepper.tripped() == [log[f"trip_{c.lower()}"][k] for c in CHANNELS_V2], k
        assert stepper.counts() == [log[f"count_{c.lower()}"][k] for c in CHANNELS_V2], k
    assert stepper.ticks == len(inputs)
    with pytest.raises(ValueError, match="16 values"):
        stepper.set_commands([0.0] * 3)


def test_the_tick_stepper_gives_commands_and_reads_telemetry_and_report_as_run_sequence_does(example_dll, config):
    dll = DutDll(example_dll)
    inputs = _inputs(900, seed=11)
    inputs[:, 0] = np.clip(inputs[:, 0], 3.0, 4.1)                                 # a pack the host does not cut at once
    inputs[:, 1] = inputs[:, 0] - 0.05
    commands = np.tile(np.asarray(COMMAND_DEFAULTS, dtype=np.float64), (len(inputs), 1))
    commands[400:, SHUTDOWN] = 1.0
    log = run_sequence(dll, config, inputs, ts_s=TS, commands=commands)
    assert set(log["fw_supply_hold"].tolist()) == {0.0, 1.0}                       # the request is answered inside the run
    stepper = TickStepper(dll, config)                                             # calls the reset entry again
    assert (stepper.has_command, stepper.has_telemetry, stepper.has_report) == (True, True, True)
    for k, row in enumerate(inputs):
        if k == 400:
            stepper.set_commands(commands[k])
        status = stepper.step(*row)
        assert (status, stepper.charge_enable, stepper.discharge_enable, stepper.fault_mask) == \
            (log["status"][k], log["charge_enable"][k], log["discharge_enable"][k], log["fault_mask"][k]), k
        assert _same(stepper.telemetry_values(), [log[c][k] for c in TELEMETRY_COLUMNS]), k
        assert _same(stepper.report_values(), [log[c][k] for c in REPORT_COLUMNS]), k
        raw = stepper.raw_report()
        assert _same([v if v > -1.0e29 else np.nan for v in raw], [log[c][k] for c in REPORT_COLUMNS]), k
    with pytest.raises(ValueError, match="v2 interface"):
        TickStepper(type("V1", (), {"interface": "v1"})(), config)


# ============================================================================================ runs with real firmware
def test_the_example_lets_its_supply_go_and_the_pack_keeps_its_charge(example_dll, config, tmp_path):
    """The pack starts below the shutdown voltage of the gauge: the host lets its supply go at tick 1219, as the
    example's scenario SCN-EXAMPLE-IDLE-LOW-VOLTAGE-01 shows for a pack that is low from power-on."""
    raw = raw_profile(pack={"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": 0.0100}, duration_s=600.0, board_current_a=0.04,
                      log={"period_s": 10.0, "event_window_s": 0.3}, stop={"signal": "fw_supply_hold", "equals": 0, "after_s": 30.0})
    record = run_long(check_profile(raw), DutDll(example_dll), config, tmp_path / "a", ts_s=TS)
    events = read_events(tmp_path / "a" / EVENTS_NAME)
    assert [(e["tick"], e["signal"], e["from"], e["to"]) for e in events] == [
        (1219, "fw_supply_hold", "1", "0"), (1219, "fw_status", "0", "32"), (1219, "rpt_power_mode", "0", "2"),
        (1220, "rpt_fault_pin", "0", "nan")]
    assert record["run"]["end"] == "stop_rule" and record["run"]["ticks"] == 1219 + 300 + 1 and record["run"]["commands"] == "none"
    assert record["dut"]["entries"] == {"command": True, "telemetry": True, "report": True}
    rows = {int(r["tick"]): r for r in rows_of(tmp_path / "a")}
    assert list(rows[0]) == list(BASE_COLUMNS) + list(TELEMETRY_COLUMNS) + list(COMMAND_COLUMNS) + list(REPORT_COLUMNS) + ["logged_for_event"]
    assert rows[1219]["pack_current_a"] == "-0.040000" and rows[1220]["pack_current_a"] == "0.000000"
    assert float(rows[1519]["soc_min"]) == float(rows[1221]["soc_min"]) < float(rows[1219]["soc_min"])
    assert (rows[1219]["charge_enable"], rows[1519]["charge_enable"], rows[1519]["discharge_enable"]) == ("1", "1", "1")
    per_tick = 0.04 * TS / (3600.0 * record["pack_model"]["cell_capacity_ah"] * 4)
    assert record["pack_model"]["final_soc"] == pytest.approx([0.0100 - 1220 * per_tick] * 3, abs=2e-8)
    sentences = " ".join(record["summary"])
    assert "After 00:02:01.9 the supply-hold pin of the firmware went from 1 to 0" in sentences and "to no value" in sentences
    # the same run again gives the same bytes
    again = run_long(check_profile(raw), DutDll(example_dll), config, tmp_path / "b", ts_s=TS)
    for name in (EVENTS_NAME, LOG_NAME):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name
    assert {k: v for k, v in again.items() if k not in ("created_utc", "run")} == {k: v for k, v in record.items() if k not in ("created_utc", "run")}


def test_a_shutdown_request_in_a_long_run_is_answered_as_in_the_scenario(example_dll, config, tmp_path):
    """Request at 3.0 s: both FETs off at 3.2 s, supply-hold pin low at 3.3 s (SCN-EXAMPLE-SHUTDOWN-REQUEST-01)."""
    raw = raw_profile(duration_s=20.0, current={"t": [0.0], "i_a": [-5.0]}, board_current_a=0.04, log={"period_s": 0.1},
                      commands={"t": [0.0, 3.0], "values": {"shutdown_request": [0, 1]}})
    record = run_long(check_profile(raw), DutDll(example_dll), config, tmp_path, ts_s=TS)
    firsts = {e["signal"]: e["tick"] for e in reversed(read_events(tmp_path / EVENTS_NAME))}
    assert (firsts["cmd_shutdown_request"], firsts["charge_enable"], firsts["discharge_enable"], firsts["fw_supply_hold"]) == (30, 32, 32, 33)
    rows = rows_of(tmp_path)
    assert [r["pack_current_a"] for r in rows[31:35]] == ["-5.040000", "-5.040000", "-0.040000", "0.000000"]
    assert record["run"]["commands"] == "given" and record["run"]["end"] == "duration"
    # the DUT did in the loop what it does when run_sequence gives it the same ticks
    inputs = np.array([[float(r[c]) for c in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c")] for r in rows])
    commands = np.array([[float(r[c]) for c in COMMAND_COLUMNS] for r in rows])
    log = run_sequence(DutDll(example_dll), config, inputs, ts_s=TS, commands=commands)
    for name in ("status", "charge_enable", "discharge_enable", "fault_mask", "fw_supply_hold", "fw_status", "rpt_power_mode"):
        assert _same([float(r[name]) for r in rows], log[name]), name


def test_the_reference_firmware_cuts_a_deep_discharge_and_the_current_stops_one_tick_later(reference_dll, config, tmp_path):
    raw = raw_profile(pack={"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": 0.02}, duration_s=600.0,
                      current={"t": [0.0], "i_a": [-10.0]}, log={"period_s": 0.1},
                      stop={"signal": "discharge_enable", "equals": 0, "after_s": 2.0})
    record = run_long(check_profile(raw), DutDll(reference_dll), config, tmp_path, ts_s=TS)
    events = read_events(tmp_path / EVENTS_NAME)
    assert [(e["signal"], e["from"], e["to"]) for e in events] == [("discharge_enable", "1", "0"), ("fault_mask", "0", "2")]
    trip = events[0]["tick"]
    rows = rows_of(tmp_path)
    assert record["run"]["stopped_by"]["at_tick"] == trip and len(rows) == trip + 21
    low = [float(r["min_group_voltage_v"]) < 2.5 for r in rows]
    assert not low[0] and all(low[trip - 49:trip + 1])                             # CUV: below 2.5 V for its delay of 50 ticks
    assert [float(r["pack_current_a"]) for r in rows[trip - 1:trip + 3]] == [-10.0, -10.0, 0.0, 0.0]
    assert float(rows[trip + 1]["min_group_voltage_v"]) > float(rows[trip]["min_group_voltage_v"])   # the load is gone
    assert record["dut"]["entries"] == {"command": False, "telemetry": False, "report": False}
    assert list(rows[0]) == list(BASE_COLUMNS) + ["logged_for_event"]


# ============================================================================================ in a process of its own
def test_a_run_in_its_own_process_gives_the_files_of_a_run_in_this_process(example_dll, config, tmp_path):
    raw = raw_profile(pack={"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": 0.0100}, duration_s=300.0, board_current_a=0.04,
                      log={"period_s": 10.0, "event_window_s": 0.3})
    here = run_long(check_profile(raw), DutDll(example_dll), config, tmp_path / "here", ts_s=TS, dut={"dll": "x"})
    seen = []
    there = run_long_isolated(check_profile(raw), example_dll, config, tmp_path / "there", ts_s=TS, dut={"dll": "x"},
                              dll_sha256=hashlib.sha256(Path(example_dll).read_bytes()).hexdigest(),
                              progress=lambda done, planned: seen.append((done, planned)))
    for name in (EVENTS_NAME, LOG_NAME):
        assert (tmp_path / "here" / name).read_bytes() == (tmp_path / "there" / name).read_bytes(), name
    assert {k: v for k, v in there.items() if k not in ("created_utc", "run")} == {k: v for k, v in here.items() if k not in ("created_utc", "run")}
    assert there["run"] | {"wall_s": 0} == here["run"] | {"wall_s": 0} and there["run"]["end"] == "duration"
    assert sorted(p.name for p in (tmp_path / "there").iterdir()) == [EVENTS_NAME, RECORD_NAME, LOG_NAME]   # nothing else is left
    assert all(planned == 300.0 and 0.0 <= done <= 300.0 for done, planned in seen)


def test_a_dll_that_is_not_the_checked_file_is_not_run(reference_dll, config, tmp_path):
    record = run_long_isolated(profile(), reference_dll, config, tmp_path, ts_s=TS, dll_sha256="0" * 64)
    assert record["run"]["end"] == "dut_problem" and record["run"]["ticks"] == 0
    assert record["dut_problem"]["reason_code"] == "DUT_RECORD_MISMATCH" and "not the file that was checked" in record["dut_problem"]["reason"]
    assert read_events(tmp_path / EVENTS_NAME) == [] and rows_of(tmp_path) == []


@pytest.mark.parametrize("variant", list(RUNTIME))
def test_a_dut_that_raises_hangs_or_ends_its_process_ends_the_run_with_a_dut_problem(runtime_dlls, config, tmp_path, variant):
    """The statement runs when the highest group is above 4.3 V: a charge of 28 A from 2.0 s on lifts the groups of a pack
    at 95 % there, so the calls of tick 20 are the ones that do not return."""
    _include, _statement, code, words = RUNTIME[variant]
    raw = raw_profile(pack={"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": 0.95}, duration_s=3600.0,
                      current={"t": [0.0, 2.0], "i_a": [0.0, 28.0]}, log={"period_s": 1.0, "event_window_s": 0.3})
    record = run_long_isolated(check_profile(raw), runtime_dlls[variant], config, tmp_path, ts_s=TS, step_time_limit_s=2.0)
    problem = record["dut_problem"]
    assert record["run"]["end"] == "dut_problem" and problem["reason_code"] == code and words in problem["reason"], problem
    assert record["run"]["ticks"] == 20 and record["run"]["simulated"] == "00:00:01.9" and record["judged"] is False
    assert problem["detail"]["tick"] == 20 and problem["detail"]["t"] == 2.0 and problem["detail"]["pack_current_a"] == 28.0
    assert problem["detail"]["max_group_voltage_v"] > 4.3 and "tick 20, after 00:00:02.0" in problem["reason"]
    ticks = [int(r["tick"]) for r in rows_of(tmp_path)]
    assert ticks[:2] == [0, 10] and max(ticks) <= 19 and float(rows_of(tmp_path)[0]["max_group_voltage_v"]) < 4.2
    assert record["summary"][-1].startswith(f"The run ended with a DUT problem ({code})")
    assert json.loads((tmp_path / RECORD_NAME).read_text(encoding="utf-8")) == record
    assert not (tmp_path / lr.REQUEST_NAME).exists() and not (tmp_path / lr.STATE_NAME).exists()
    if variant == "crash":                         # the process of the run wrote the record itself, with the ticks before
        assert ticks == [0, 10, 17, 18, 19] and "written_by" not in record and problem["detail"]["exception"] == "OSError"
    else:                                          # the record was written from what that process left
        assert ticks == [0, 10] and "the files the process of the run left" in record["written_by"]
        assert (problem["detail"].get("exit_code") is None) == (variant == "hang")
    if variant == "exit0":
        assert "exit code 0" in problem["reason"]
    if variant == "hang":
        assert "within 2 s" in problem["reason"]


def test_what_a_dut_prints_is_kept_and_cannot_fill_the_disk(runtime_dlls, config, tmp_path):
    """The DUT prints 41 bytes in every tick: three simulated hours are 4.4 MB. Above the limit the older part goes."""
    raw = raw_profile(duration_s=3 * 3600.0, log={"period_s": 600.0})
    record = run_long_isolated(check_profile(raw), runtime_dlls["chatty"], config, tmp_path / "bounded", ts_s=TS,
                               output_limit_bytes=200_000)
    assert record["run"]["end"] == "duration" and record["run"]["ticks"] == 108001 and record["dut_problem"] is None
    printed = (tmp_path / "bounded" / lr.OUTPUT_NAME).read_bytes()
    assert printed.startswith(b"[output before this line was removed: more than 200000 bytes]") and len(printed) < 1_600_000
    assert b"a line of forty characters from the DUT" in printed or len(printed) < 200                 # what came after the last cut
    # under the limit everything is kept
    raw["duration_s"] = 60.0
    run_long_isolated(check_profile(raw), runtime_dlls["chatty"], config, tmp_path / "all", ts_s=TS)
    printed = (tmp_path / "all" / lr.OUTPUT_NAME).read_bytes().replace(b"\r\n", b"\n")
    assert printed == b"a line of forty characters from the DUT\n" * 601


# ============================================================================================ the command line
def _cli(*args) -> list:
    return ["long-run", *[str(a) for a in args], "--reqset", str(M50T), "--dut-params", str(PARAMS_V2)]


def test_the_command_line_makes_a_long_run_and_says_that_nothing_is_judged(example_dll, tmp_path, capsys):
    prof = tmp_path / "profile.yaml"
    prof.write_text(json.dumps(raw_profile(pack={"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": 0.0100}, duration_s=600.0,
                                           board_current_a=0.04, log={"period_s": 10.0, "event_window_s": 0.3},
                                           stop={"signal": "fw_supply_hold", "equals": 0, "after_s": 10.0})), encoding="utf-8")
    assert main(_cli(prof, "--dll", example_dll, "--out", tmp_path / "runs")) == EXIT_OK
    out = capsys.readouterr().out
    (folder,) = list((tmp_path / "runs").iterdir())
    assert folder.name == f"LONG-{datetime.now():%Y%m%d}-0001" and folder.name in out
    assert "6001 ticks of 0.1 s), every tick is executed" in out and "not judged: " + lr.NOT_JUDGED in out
    assert "After 00:02:01.9 the supply-hold pin of the firmware went from 1 to 0" in out and "4 events" in out
    assert "this firmware keeps internal state" in out                             # the note of a DUT with static variables
    record = json.loads((folder / RECORD_NAME).read_text(encoding="utf-8"))
    assert record["run"]["end"] == "stop_rule" and record["run"]["ticks"] == 1320 and record["id"] == "LONG-TEST-01"
    assert record["dut"]["dll"] == str(example_dll) and len(record["dut"]["dll_sha256"]) == 64 and record["dut"]["build_record_status"] == "ok"
    assert record["dut"]["reqset"]["id"] == "REQSET-M50T-3S4P-V0" and record["profile"]["sha256"] == check_profile(json.loads(prof.read_text(encoding="utf-8"))).sha256()
    names = {p.name for p in folder.iterdir()}
    assert {RECORD_NAME, EVENTS_NAME, LOG_NAME} <= names <= {RECORD_NAME, EVENTS_NAME, LOG_NAME, "long_run.png"}
    assert not list((tmp_path / "runs").glob("RUN-*"))                             # a long run is no judged run


def test_the_command_line_refuses_what_cannot_be_run(reference_dll, tmp_path, capsys):
    prof = tmp_path / "profile.yaml"
    prof.write_text(json.dumps(raw_profile()), encoding="utf-8")
    assert main(_cli(prof, "--dll", tmp_path / "missing" / "bms_dut_v2.dll", "--out", tmp_path / "runs")) == EXIT_DUT
    out = capsys.readouterr().out
    assert "no run was made" in out and "DUT problem DUT_" in out and not (tmp_path / "runs").exists()
    assert main(_cli(tmp_path / "nope.yaml", "--dll", reference_dll, "--out", tmp_path / "runs")) == EXIT_USAGE
    prof.write_text(json.dumps(raw_profile(duration_s=10 * 86400, log={"period_s": 0.1})), encoding="utf-8")
    assert main(_cli(prof, "--dll", reference_dll, "--out", tmp_path / "runs")) == EXIT_USAGE
    assert "log.max_rows" in capsys.readouterr().err and not (tmp_path / "runs").exists()
    prof.write_text(json.dumps(raw_profile()), encoding="utf-8")
    assert main(_cli(prof, "--dll", reference_dll, "--out", tmp_path / "runs", "--step-time-limit", "0")) == EXIT_USAGE


def test_the_command_line_reports_a_dut_that_hangs_with_exit_code_3(runtime_dlls, tmp_path, capsys):
    prof = tmp_path / "profile.yaml"
    prof.write_text(json.dumps(raw_profile(pack={"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": 0.95}, duration_s=3600.0,
                                           current={"t": [0.0, 2.0], "i_a": [0.0, 28.0]})), encoding="utf-8")
    rc = main(_cli(prof, "--dll", runtime_dlls["hang"], "--out", tmp_path / "runs", "--step-time-limit", "2"))
    out = capsys.readouterr().out
    assert rc == EXIT_DUT and "The run ended with a DUT problem (DUT_RUNTIME): the DUT did not return within 2 s" in out
    assert "a DUT problem ended the run; exit code 3" in out and "not judged" in out
    (folder,) = list((tmp_path / "runs").iterdir())
    record = json.loads((folder / RECORD_NAME).read_text(encoding="utf-8"))
    assert record["dut_problem"]["detail"]["tick"] == 20 and record["run"]["ticks"] == 20


# ============================================================================================ the plot
def test_the_plot_of_a_long_run_is_drawn_from_its_folder(monkeypatch, tmp_path):
    pytest.importorskip("matplotlib")
    from bms_core.report.long_run import PLOT_NAME, plot_long_run, time_axis
    assert (time_axis(600.0), time_axis(86400.0), time_axis(10 * 86400.0)) == ((60.0, "min"), (3600.0, "h"), (86400.0, "d"))
    assert plot_long_run(tmp_path) is None                                         # no run in the folder
    raw = raw_profile(duration_s=30.0, board_current_a=0.04, log={"period_s": 1.0, "event_window_s": 0.3})
    run_fake(monkeypatch, tmp_path / "ok", lambda k, *a: {"telemetry": telemetry(1.0 if k < 200 else 0.0)}, raw, telemetry=True)
    png = plot_long_run(tmp_path / "ok")
    assert png == tmp_path / "ok" / PLOT_NAME and png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and png.stat().st_size > 20000

    def crash(k, *a):
        if k == 150:
            raise OSError("exception: access violation reading 0x0000000000000010")
        return {}
    run_fake(monkeypatch, tmp_path / "problem", crash, raw)
    assert plot_long_run(tmp_path / "problem").stat().st_size > 20000
    (tmp_path / "problem" / LOG_NAME).write_text(",".join(BASE_COLUMNS) + ",logged_for_event\n", encoding="utf-8")
    assert plot_long_run(tmp_path / "problem") is None                             # a log without rows
    assert EVENT_COLUMNS[:4] == ("t", "tick", "after", "signal")
