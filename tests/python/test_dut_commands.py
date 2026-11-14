"""The optional command and report entries of the DUT interface: what reaches the pack from outside, and what the
firmware sends out.

Decision of the team lead of 2026-11-13: the firmware of a pack also takes commands (requests of a system controller,
a button, a charger, a heartbeat) and sends reports (what it asks of a charger, the limits it grants, an alive
counter, a fault pin, its power mode). In a first step the platform gives the commands, records both and draws them;
judging the answer to a command comes later. A DUT takes part through two optional entries,
``void bms_dut_command_v2(const float commands[16])`` and ``void bms_dut_report_v2(float values[16])``
(dut/interface/bms_dut_v2_command.h, bms_dut_v2_report.h). Expectations:

* headers, builder, loader, the scenario contract and the column rules name the same sixteen values in the same order,
  with the same defaults;
* the builder exports an entry when the sources define it in the form of its header and names it in the build record;
  another form is interface_failed; the export file is written for the build and lists the entries in a fixed order;
* the loader hands the DUT the command values of a tick before the step and asks for the report after it; the run log
  gets sixteen ``cmd_*`` and sixteen ``rpt_*`` columns; a slot without a value is NaN; a DUT without the entries is
  run as before;
* a scenario sets commands per segment; a segment without commands keeps the evidence key it had;
* a host run of a DUT with the command entry is judged on the ticks before the first command that leaves its default,
  and one CHK-COMMAND-RESPONSE INCONCLUSIVE (REQ_UNDEFINED) says that the rest is recorded and not judged; a DUT
  without the entry is judged over the whole run;
* a host run writes commands.csv and report.csv next to signals.csv (contracts/signals_csv/1, part 1.2) and names
  them in the run record;
* the run plot draws the commands that leave their default and the report; a run without these files has no such
  panel.

Builds need MSVC x64 (found with vswhere or BMS_VCVARS64); without it those tests are skipped, the others run.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pytest
import yaml

from bms_core import dut_build as db
from bms_core.cli import main
from bms_core.dut_build import build_dut
from bms_core.harness_a import DutConfig, DutDll, run_sequence
from bms_core.harness_a.dll_runner import (COMMAND_COLUMNS, COMMAND_DEFAULTS, COMMAND_ENTRY_V2, DEFAULT_DLL_V2, REPORT_COLUMNS,
                                           REPORT_ENTRY_V2, command_array, command_onset, commands_from_segments, log_before)
from bms_core.scenarios import ScenarioSpec, Segment

ROOT = Path(__file__).resolve().parents[2]
OK = ROOT / "tests" / "fixtures" / "team_fw" / "ok"
COMMAND_HEADER = ROOT / "dut" / "interface" / "bms_dut_v2_command.h"
REPORT_HEADER = ROOT / "dut" / "interface" / "bms_dut_v2_report.h"
CONTRACT = ROOT / "contracts" / "signals_csv" / "1"
SCENARIO_SCHEMA = ROOT / "contracts" / "scenario" / "1" / "scenario.schema.json"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
PARAMS_V2 = ROOT / "dut" / "dut_params_v2.json"
OT_SCENARIO = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0" / "SCN-OT-THR-AT-01.yaml"
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")

# A DUT part that keeps the commands it was given and sends them back as its report; report value 4 (the alive counter)
# is the number of times the command entry was called. Its reset entry puts both back.
ECHO = '''#include "bms_dut_v2_command.h"
#include "bms_dut_v2_report.h"
#include "bms_dut_v2_reset.h"

static float s_given[BMS_DUT_V2_COMMAND_VALUES];
static unsigned int s_calls;

void bms_dut_reset_v2(void)
{
    unsigned int i;

    for (i = 0U; i < BMS_DUT_V2_COMMAND_VALUES; ++i) {
        s_given[i] = BMS_DUT_V2_CMD_NONE;
    }
    s_calls = 0U;
}

void bms_dut_command_v2(const float commands[BMS_DUT_V2_COMMAND_VALUES])
{
    unsigned int i;

    for (i = 0U; i < BMS_DUT_V2_COMMAND_VALUES; ++i) {
        s_given[i] = commands[i];
    }
    s_calls += 1U;
}

void bms_dut_report_v2(float values[BMS_DUT_V2_REPORT_VALUES])
{
    unsigned int i;

    for (i = 0U; i < BMS_DUT_V2_REPORT_VALUES; ++i) {
        values[i] = s_given[i];
    }
    values[BMS_DUT_V2_RPT_ALIVE_COUNTER] = (float)s_calls;
}
'''
COMMAND_BODY = "{\n    (void)commands;\n}\n"
REPORT_BODY = "{\n    unsigned int i;\n\n    for (i = 0U; i < 16U; ++i) {\n        values[i] = -1.0e30f;\n    }\n    values[6] = 2.0f;\n}\n"
ACCEPTED = {
    "command_array_with_a_number": "void bms_dut_command_v2(const float commands[16])\n" + COMMAND_BODY,
    "command_pointer": "void bms_dut_command_v2(const float *commands)\n" + COMMAND_BODY,
    "report_array_with_a_number": "void bms_dut_report_v2(float values[16])\n" + REPORT_BODY,
    "report_pointer": "void bms_dut_report_v2(float *values)\n" + REPORT_BODY,
}
REJECTED = {
    "command_that_may_be_written": ("command", "void bms_dut_command_v2(float commands[16])\n{\n    commands[0] = 0.0f;\n}\n"),
    "command_that_returns_a_value": ("command", "int bms_dut_command_v2(const float commands[16])\n{\n    return (int)commands[0];\n}\n"),
    "report_of_another_type": ("report", "void bms_dut_report_v2(double values[16])\n{\n    values[0] = 0.0;\n}\n"),
    "report_that_cannot_be_written": ("report", "float g_first;\n\nvoid bms_dut_report_v2(const float values[16])\n{\n    g_first = values[0];\n}\n"),
}
STATIC = ("static void bms_dut_command_v2(const float commands[16])\n" + COMMAND_BODY + "\n"
          "void use_it(void)\n{\n    float none[16] = {0.0f};\n\n    bms_dut_command_v2(none);\n}\n")


def _build(tmp: Path, name: str, extra_source: str):
    src = tmp / f"{name}_src"
    src.mkdir()
    (src / "extra.c").write_text(extra_source, encoding="utf-8", newline="\n")
    return build_dut([OK / "Core" / "Src" / "team_bms_protect.c", src / "extra.c"], [OK / "Core" / "Inc"], tmp / name)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    tmp = tmp_path_factory.mktemp("commands")
    out = {name: _build(tmp, name, text) for name, text in ACCEPTED.items()}
    out.update({name: _build(tmp, name, text) for name, (_, text) in REJECTED.items()})
    out["static"] = _build(tmp, "static", STATIC)
    out["echo"] = _build(tmp, "echo", ECHO)
    # the same two source files once more, into another output folder
    out["echo_again"] = build_dut([OK / "Core" / "Src" / "team_bms_protect.c", tmp / "echo_src" / "extra.c"], [OK / "Core" / "Inc"],
                                  tmp / "echo_again")
    return out


@pytest.fixture(scope="module")
def cfg() -> DutConfig:
    p = json.loads(PARAMS_V2.read_text(encoding="utf-8"))
    return DutConfig.from_flat(p["thresholds"], p["delays"])


def _normal(n: int) -> np.ndarray:
    return np.tile(np.array([4.0, 3.9, 0.0, 25.0]), (n, 1))


# ----------------------------------------------------------------------------- headers, builder, loader, contracts agree
def _indices(text: str, prefix: str) -> list[str]:
    found = {m.group(1): int(m.group(2)) for m in re.finditer(rf"#define\s+{prefix}(\w+)\s+(\d+)U", text)}
    return [name for name, _ in sorted(found.items(), key=lambda kv: kv[1])]


def test_headers_builder_loader_and_contracts_name_the_same_sixteen_commands():
    text = db.strip_c_comments(COMMAND_HEADER.read_text(encoding="utf-8"))
    assert int(re.search(r"#define\s+BMS_DUT_V2_COMMAND_VALUES\s+(\d+)U", text).group(1)) == 16 == len(db.COMMAND_NAMES)
    named = [n.lower() for n in _indices(text, "BMS_DUT_V2_CMD_") if n not in ("FIRST_SPARE",)]
    assert named == list(db.COMMAND_NAMES[:10]) and db.COMMAND_NAMES[10:] == tuple(f"spare_{k}" for k in range(10, 16))
    assert re.search(r"#define\s+BMS_DUT_V2_CMD_FIRST_SPARE\s+10U", text)
    assert re.search(r"void\s+bms_dut_command_v2\s*\(\s*const\s+float\s+commands\s*\[\s*BMS_DUT_V2_COMMAND_VALUES\s*\]\s*\)\s*;", text)
    # the defaults of a pack that runs on its own: header, builder, loader and the column rules
    macro = re.search(r"#define\s+BMS_DUT_V2_CMD_DEFAULTS\s*\\\s*\{([^}]*)\}", text).group(1).replace("\\", " ")
    in_header = [None if "NONE" in v else float(v.strip().rstrip("f")) for v in macro.split(",")]
    assert in_header == list(db.COMMAND_DEFAULTS) == [1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0] + [None] * 6
    assert [None if math.isnan(v) else v for v in COMMAND_DEFAULTS] == in_header
    assert COMMAND_COLUMNS == tuple("cmd_" + name for name in db.COMMAND_NAMES)
    assert db.COMMAND_ENTRY == COMMAND_ENTRY_V2 == "bms_dut_command_v2"
    rules = yaml.safe_load((CONTRACT / "commands_columns.yaml").read_text(encoding="utf-8"))
    assert rules["file"] == "commands.csv" and rules["optional"] is True and rules["part"] == "1.2"
    assert [c["name"] for c in rules["columns"]] == ["t", *COMMAND_COLUMNS] == rules["layouts"]["tier_a"]["columns"]
    assert [c.get("index") for c in rules["columns"]] == [None, *range(16)]
    assert [c.get("default") for c in rules["columns"][1:]] == in_header
    schema = json.loads(SCENARIO_SCHEMA.read_text(encoding="utf-8"))
    assert schema["$defs"]["command"]["enum"] == list(db.COMMAND_NAMES)
    from bms_core.report.render import command_defaults
    assert command_defaults() == {c: d for c, d in zip(COMMAND_COLUMNS, in_header) if d is not None}


def test_headers_builder_loader_and_contracts_name_the_same_sixteen_report_values():
    text = db.strip_c_comments(REPORT_HEADER.read_text(encoding="utf-8"))
    assert int(re.search(r"#define\s+BMS_DUT_V2_REPORT_VALUES\s+(\d+)U", text).group(1)) == 16 == len(db.REPORT_NAMES)
    named = [n.lower() for n in _indices(text, "BMS_DUT_V2_RPT_") if n not in ("FIRST_SPARE",)]
    assert named == list(db.REPORT_NAMES[:10]) and db.REPORT_NAMES[10:] == tuple(f"spare_{k}" for k in range(10, 16))
    assert re.search(r"void\s+bms_dut_report_v2\s*\(\s*float\s+values\s*\[\s*BMS_DUT_V2_REPORT_VALUES\s*\]\s*\)\s*;", text)
    modes = {m.group(1): float(m.group(2)) for m in re.finditer(r"#define\s+BMS_DUT_V2_POWER_(\w+)\s+([\d.]+)f", text)}
    assert modes == {"RUN": 0.0, "LOW": 1.0, "SHUTDOWN": 2.0}
    assert REPORT_COLUMNS == tuple("rpt_" + name for name in db.REPORT_NAMES)
    assert db.REPORT_ENTRY == REPORT_ENTRY_V2 == "bms_dut_report_v2"
    rules = yaml.safe_load((CONTRACT / "report_columns.yaml").read_text(encoding="utf-8"))
    assert rules["file"] == "report.csv" and rules["optional"] is True and rules["part"] == "1.2"
    assert [c["name"] for c in rules["columns"]] == ["t", *REPORT_COLUMNS] == rules["layouts"]["tier_a"]["columns"]
    assert [c.get("index") for c in rules["columns"]] == [None, *range(16)]


def test_the_optional_entries_are_listed_in_the_order_an_export_file_has():
    assert list(db.OPTIONAL_ENTRIES) == ["reset", "command", "telemetry", "report"]
    assert [e["symbol"] for e in db.OPTIONAL_ENTRIES.values()] == ["bms_dut_reset_v2", "bms_dut_command_v2", "bms_dut_telemetry_v2",
                                                                   "bms_dut_report_v2"]
    for entry in db.OPTIONAL_ENTRIES.values():
        assert entry["header"].is_file() and entry["symbol"] in entry["header"].read_text(encoding="utf-8")
    assert tuple(int(x) for x in db.BUILDER_VERSION.split(".")) >= (1, 5, 0)


# ----------------------------------------------------------------------------- the builder
@needs_msvc
@pytest.mark.parametrize("name", sorted(ACCEPTED))
def test_an_entry_in_the_form_of_its_header_is_exported_and_recorded(built, name):
    r = built[name]
    assert r.status == "ok" and r.ok, r.reason
    key = name.split("_")[0]
    symbol = db.OPTIONAL_ENTRIES[key]["symbol"]
    assert r.record[key] == {"entry": symbol, "values": list(db.OPTIONAL_ENTRIES[key]["values"])}
    assert r.record["command" if key == "report" else "report"] is None and r.record["telemetry"] is None
    assert r.record["dll"]["exports"] == sorted(["bms_dut_step_v2", symbol])
    export_file = Path(r.record["def_file"]["path"])
    assert r.record["def_file"]["generated"] is True and export_file.parent == Path(r.dll).parent
    assert export_file.read_text(encoding="ascii").split("EXPORTS", 1)[1].split() == ["bms_dut_step_v2", symbol]


@needs_msvc
@pytest.mark.parametrize("name", sorted(REJECTED))
def test_an_entry_in_another_form_is_an_interface_failure(built, name):
    r = built[name]
    key = REJECTED[name][0]
    assert r.status == "interface_failed" and not r.ok and r.reason_code == db.DUT_INTERFACE, r.reason
    assert f"the {key} entry must be defined as '{db.OPTIONAL_ENTRIES[key]['form']}'" in r.reason
    assert db.OPTIONAL_ENTRIES["command"]["form"] == "void bms_dut_command_v2(const float commands[16])"
    assert db.OPTIONAL_ENTRIES["report"]["form"] == "void bms_dut_report_v2(float values[16])"
    assert r.dll is None or not Path(r.dll).exists()


@needs_msvc
def test_a_static_entry_is_an_interface_failure(built):
    r = built["static"]
    assert r.status == "interface_failed" and "bms_dut_command_v2 is defined static" in r.reason


@needs_msvc
def test_the_export_file_lists_every_entry_the_sources_define_and_does_not_depend_on_the_output_folder(built):
    a, b = built["echo"].record, built["echo_again"].record
    assert a["dll"]["exports"] == ["bms_dut_command_v2", "bms_dut_report_v2", "bms_dut_reset_v2", "bms_dut_step_v2"]
    listed = Path(a["def_file"]["path"]).read_text(encoding="ascii").split("EXPORTS", 1)[1].split()
    assert listed == ["bms_dut_step_v2", "bms_dut_reset_v2", "bms_dut_command_v2", "bms_dut_report_v2"]
    assert a["internal_state"]["reset_entry"] == "bms_dut_reset_v2" and a["command"] and a["report"] and a["telemetry"] is None
    # the same sources built into another folder: another export file, the same content, the same DLL, the same inputs
    assert a["def_file"]["path"] != b["def_file"]["path"] and a["def_file"]["sha256"] == b["def_file"]["sha256"]
    assert a["dll"]["sha256"] == b["dll"]["sha256"] and a["inputs_sha256"] == b["inputs_sha256"]
    assert db.verify_build_record(built["echo"].dll)[0] is True


# ----------------------------------------------------------------------------- the loader and the run log
@needs_msvc
def test_the_loader_gives_the_commands_before_the_step_and_asks_for_the_report_after_it(built, cfg):
    dll = DutDll(built["echo"].dll)
    assert dll.has_command and dll.has_report and not dll.has_telemetry
    n = 40
    table = command_array(None, n)
    assert table.shape == (n, 16) and np.array_equal(table[0], np.asarray(COMMAND_DEFAULTS), equal_nan=True)
    table[10:20, COMMAND_COLUMNS.index("cmd_shutdown_request")] = 1.0
    table[25:, COMMAND_COLUMNS.index("cmd_spare_12")] = 3.5
    log = run_sequence(dll, cfg, _normal(n), ts_s=0.1, commands=table)
    for j, column in enumerate(COMMAND_COLUMNS):
        assert np.array_equal(np.asarray(log[column]), table[:, j], equal_nan=True), column     # what the DUT was given
    # the report of tick k is what the DUT was given before tick k: the command comes first, the report last
    for j, column in enumerate(REPORT_COLUMNS):
        if column != "rpt_alive_counter":
            assert np.array_equal(np.asarray(log[column]), table[:, j], equal_nan=True), column
    assert np.asarray(log["rpt_alive_counter"]).tolist() == [float(k + 1) for k in range(n)]    # once per tick, after a reset
    assert np.isnan(log["rpt_spare_15"]).all() and np.isnan(log["cmd_spare_15"]).all()          # a slot without a value

    defaults = run_sequence(dll, cfg, _normal(5), ts_s=0.1)                                     # no commands: the defaults
    assert np.asarray(log["rpt_alive_counter"])[:5].tolist() == np.asarray(defaults["rpt_alive_counter"]).tolist()
    assert np.asarray(defaults["cmd_charge_request"]).tolist() == [1.0] * 5 and np.asarray(defaults["rpt_charge_voltage_v"]).tolist() == [1.0] * 5
    with pytest.raises(ValueError, match="commands must have the shape"):
        run_sequence(dll, cfg, _normal(5), ts_s=0.1, commands=table)
    with pytest.raises(ValueError, match="a command needs 16 values"):
        dll.command([1.0, 2.0])


def test_a_dut_without_the_entries_is_run_as_before(cfg):
    dll = DutDll(DEFAULT_DLL_V2)
    assert not dll.has_command and not dll.has_report and dll.report() is None
    dll.command(list(COMMAND_DEFAULTS))                                         # does nothing
    table = command_array(None, 5)
    table[:, 2] = 1.0
    a = run_sequence(dll, cfg, _normal(5), ts_s=0.1, commands=table)            # the commands never reach this DUT
    b = run_sequence(dll, cfg, _normal(5), ts_s=0.1)
    assert list(a) == list(b) and not [k for k in a if k.startswith(("cmd_", "rpt_"))]
    assert command_onset(a) is None


@needs_msvc
def test_the_judged_columns_do_not_depend_on_the_entries(built, cfg):
    """The team firmware with the echo part gives the log of the same firmware without it, plus the 32 columns."""
    plain = build_dut([OK / "Core" / "Src" / "team_bms_protect.c"], [OK / "Core" / "Inc"], Path(built["echo"].dll).parent.parent / "plain")
    assert plain.ok, plain.reason
    stim = np.array([[4.0, 3.9, 0.0, 25.0]] * 30 + [[4.3, 3.9, 0.0, 25.0]] * 60 + [[4.0, 3.9, 0.0, 25.0]] * 40
                    + [[4.0, 3.9, 0.0, 60.0]] * 60 + [[np.nan, 3.9, 0.0, 25.0]] * 3 + [[4.0, 3.9, 0.0, 25.0]] * 30)
    table = command_array(None, len(stim))
    table[50:, 2] = 1.0
    a = run_sequence(DutDll(built["echo"].dll), cfg, stim, ts_s=0.1, commands=table)
    b = run_sequence(DutDll(plain.dll), cfg, stim, ts_s=0.1)
    assert set(a) - set(b) == set(COMMAND_COLUMNS + REPORT_COLUMNS)
    for column in b:
        assert np.array_equal(np.asarray(a[column]), np.asarray(b[column]), equal_nan=True), column
    assert int(np.count_nonzero(np.asarray(b["fault_mask"]))) > 50          # the sequence does reach trips


# ----------------------------------------------------------------------------- scenarios
def test_a_scenario_sets_commands_per_segment():
    segments = [Segment(3, {}), Segment(2, {}, {"shutdown_request": 1, "spare_10": 2.5}), Segment(1, {}, {"heartbeat": 0})]
    table = commands_from_segments(segments)
    assert table.shape == (6, 16)
    shutdown, spare, heartbeat = (COMMAND_COLUMNS.index("cmd_" + n) for n in ("shutdown_request", "spare_10", "heartbeat"))
    assert table[:, shutdown].tolist() == [0, 0, 0, 1, 1, 0]                 # a command a segment leaves out is at its default
    assert table[:, heartbeat].tolist() == [1, 1, 1, 1, 1, 0]
    assert np.array_equal(table[:, spare], [np.nan] * 3 + [2.5, 2.5] + [np.nan], equal_nan=True)
    assert commands_from_segments([Segment(3, {}), Segment(2, {"pack_current_a": 1.0})]) is None      # nothing to give
    with pytest.raises(ValueError, match="unknown command 'shutdown'"):
        commands_from_segments([Segment(1, {}, {"shutdown": 1})])


def test_a_segment_without_commands_keeps_its_evidence_key():
    spec = ScenarioSpec.load(OT_SCENARIO)
    key = spec.sha256()
    assert all(seg.commands == {} for seg in spec.segments) and "commands" not in json.dumps(spec.to_dict())
    with_command = ScenarioSpec.from_dict(spec.to_dict())
    with_command.segments[-1].commands = {"shutdown_request": 1}
    assert with_command.sha256() != key and with_command.to_dict()["segments"][-1]["commands"] == {"shutdown_request": 1}
    assert ScenarioSpec.from_dict(with_command.to_dict()).sha256() == with_command.sha256()            # it survives the record
    assert ScenarioSpec.from_dict(spec.to_dict()).sha256() == key


def _scenario(tmp: Path, name: str, segments: list) -> Path:
    path = tmp / f"{name}.yaml"
    path.write_text(yaml.safe_dump({"id": name, "tier": "A", "verifies": ["REQ-OT-TRIP-01"], "expect": "trip", "version": "1.0.0",
                                    "segments": segments, "faults": []}, sort_keys=False), encoding="utf-8", newline="\n")
    return path


# ----------------------------------------------------------------------------- judging and the run folder
def _run(tmp: Path, scenario: Path, dll) -> tuple[int, dict, Path]:
    out = tmp / f"runs_{scenario.stem}_{Path(dll).parent.name if dll else 'native'}"
    code = main(["run", str(scenario), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2), "--out", str(out)]
                + (["--dll", str(dll)] if dll else []))
    (run,) = [p for p in out.iterdir() if p.is_dir()]
    return code, json.loads((run / "run_record.json").read_text(encoding="utf-8")), run


COOL = {"max_group_voltage_v": 4.0, "min_group_voltage_v": 3.9, "temperature_c": 25.0}
# the stimulus of the generated SCN-OT-THR-AT-01: over-temperature trips at tick 59 and recovers at tick 119
TRIP_AND_RECOVERY = [{"ticks": 10, "values": {"temperature_c": "nominal"}}, {"ticks": 60, "values": {"temperature_c": "thr"}},
                     {"ticks": 60, "values": {"temperature_c": "rec+1ulp"}}]


@needs_msvc
def test_a_run_with_a_command_is_judged_on_the_ticks_before_it(built, tmp_path):
    """Trip and recovery of the over-temperature protection lie before the command, which comes at tick 130."""
    scenario = _scenario(tmp_path, "SCN-TEST-COMMAND-LATE", TRIP_AND_RECOVERY + [{"ticks": 20, "values": {}, "commands": {"shutdown_request": 1}}])
    code, rec, run = _run(tmp_path, scenario, built["echo"].dll)
    checks = {c["check_id"]: c for c in rec["results"]["checks"]}
    assert code == 0 and rec["results"]["verdict"] == "INCONCLUSIVE"
    judged = ["CHK-TRIP-LATENCY", "CHK-FET-CHARGE_ENABLE-DURING", "CHK-FET-DISCHARGE_ENABLE-DURING", "CHK-FAULTMASK",
              "CHK-RECOVERY-LATENCY", "CHK-TRACE-REFMODEL"]
    assert [c["check_id"] for c in rec["results"]["checks"]] == judged + ["CHK-COMMAND-RESPONSE"]
    assert all(checks[cid]["verdict"] == "PASS" for cid in judged)                   # as for the scenario without a command
    assert "130 defined ticks" in checks["CHK-TRACE-REFMODEL"]["reason"]             # the ticks before the command
    answer = checks["CHK-COMMAND-RESPONSE"]
    assert (answer["verdict"], answer["reason_code"], answer["req_id"]) == ("INCONCLUSIVE", "REQ_UNDEFINED", "REQ-OT-TRIP-01")
    assert answer["measured"] == {"first_command_tick": 130, "ticks_judged": 130, "ticks_recorded_only": 20, "commands": ["shutdown_request"]}
    assert "recorded, not judged" in answer["reason"]
    assert rec["scenario"]["ticks"] == 150                                           # the whole run is recorded

    # a DUT without the command entry is not given the command, and is judged over the whole run
    code, rec, _ = _run(tmp_path, scenario, None)
    assert code == 0 and rec["results"]["verdict"] == "PASS" and [c["check_id"] for c in rec["results"]["checks"]] == judged
    assert "150 defined ticks" in rec["results"]["checks"][-1]["reason"]
    assert rec["artifacts"] == {"signals_csv": "signals.csv"}


@needs_msvc
def test_a_command_in_the_first_tick_leaves_nothing_to_judge(built, tmp_path):
    scenario = _scenario(tmp_path, "SCN-TEST-COMMAND-FIRST", [{"ticks": 20, "values": COOL, "commands": {"heartbeat": 0, "button": 1}}])
    code, rec, _ = _run(tmp_path, scenario, built["echo"].dll)
    assert code == 0 and rec["results"]["verdict"] == "INCONCLUSIVE"
    assert [c["check_id"] for c in rec["results"]["checks"]] == ["CHK-COMMAND-RESPONSE"]
    assert rec["results"]["checks"][0]["measured"] == {"first_command_tick": 0, "ticks_judged": 0, "ticks_recorded_only": 20,
                                                       "commands": ["button", "heartbeat"]}


@needs_msvc
def test_a_scenario_whose_commands_stay_at_their_defaults_is_judged_as_before(built, tmp_path):
    segments = [dict(seg) for seg in TRIP_AND_RECOVERY]
    segments[-1]["commands"] = {"charge_request": 1, "shutdown_request": 0}
    with_defaults = _scenario(tmp_path, "SCN-TEST-COMMAND-DEFAULTS", segments)
    code, rec, _ = _run(tmp_path, with_defaults, built["echo"].dll)
    assert code == 0 and rec["results"]["verdict"] == "PASS"
    assert "CHK-COMMAND-RESPONSE" not in [c["check_id"] for c in rec["results"]["checks"]]


def test_the_first_command_of_a_log_is_the_first_value_off_its_default():
    n = 10
    log = {"t": np.arange(n) * 0.1, "ts_s": 0.1, **{c: np.full(n, d) for c, d in zip(COMMAND_COLUMNS, COMMAND_DEFAULTS)}}
    assert command_onset(log) is None and command_onset({"t": log["t"]}) is None
    log["cmd_heartbeat"] = np.array([1.0] * 7 + [0.0] * 3)
    log["cmd_spare_11"] = np.array([np.nan] * 4 + [0.0] * 6)                     # a slot without a default: any value counts
    assert command_onset(log) == (4, ["heartbeat", "spare_11"])
    cut = log_before(log, 4)
    assert len(cut["t"]) == 4 and cut["ts_s"] == 0.1 and len(cut["cmd_heartbeat"]) == 4 and len(log["t"]) == n


def _csv(path: Path) -> tuple[list[str], list[list[str]]]:
    lines = path.read_text(encoding="utf-8").split("\n")
    assert lines[-1] == "" and "\r" not in path.read_text(encoding="utf-8")
    return lines[0].split(","), [ln.split(",") for ln in lines[1:-1]]


@needs_msvc
def test_a_host_run_writes_commands_csv_and_report_csv_next_to_signals_csv(built, tmp_path):
    scenario = _scenario(tmp_path, "SCN-TEST-COMMAND-FILES", [
        {"ticks": 10, "values": COOL}, {"ticks": 20, "values": COOL, "commands": {"shutdown_request": 1, "spare_13": -4.25}}])
    _, rec, run = _run(tmp_path, scenario, built["echo"].dll)
    assert rec["artifacts"] == {"signals_csv": "signals.csv", "commands_csv": "commands.csv", "report_csv": "report.csv"}
    assert sorted(p.name for p in run.iterdir()) == ["commands.csv", "report.csv", "run_record.json", "signals.csv"]
    sig_header, sig_rows = _csv(run / "signals.csv")
    signal_rules = yaml.safe_load((CONTRACT / "columns.yaml").read_text(encoding="utf-8"))
    assert sig_header == signal_rules["layouts"]["tier_a_v2"]["columns"]              # signals.csv keeps its layout
    for name, columns in (("commands", COMMAND_COLUMNS), ("report", REPORT_COLUMNS)):
        rules = yaml.safe_load((CONTRACT / f"{name}_columns.yaml").read_text(encoding="utf-8"))
        header, rows = _csv(run / f"{name}.csv")
        assert header == rules["layouts"]["tier_a"]["columns"] == ["t", *columns]
        assert len(rows) == len(sig_rows) == 30 and [r[0] for r in rows] == [r[0] for r in sig_rows]      # the same tick times
        assert all(len(r) == len(header) for r in rows)
    header, rows = _csv(run / "commands.csv")
    assert [float(r[header.index("cmd_shutdown_request")]) for r in rows] == [0.0] * 10 + [1.0] * 20
    assert [r[header.index("cmd_spare_13")] for r in rows] == ["nan"] * 10 + ["-4.25"] * 20
    assert {r[header.index("cmd_spare_15")] for r in rows} == {"nan"}
    header, rows = _csv(run / "report.csv")
    assert [float(r[header.index("rpt_alive_counter")]) for r in rows] == [float(k + 1) for k in range(30)]


@needs_msvc
def test_a_dut_with_one_of_the_entries_gets_one_file(built, tmp_path):
    scenario = _scenario(tmp_path, "SCN-TEST-COMMAND-ONE", [{"ticks": 10, "values": COOL}, {"ticks": 5, "values": COOL, "commands": {"button": 1}}])
    _, rec, run = _run(tmp_path, scenario, built["report_pointer"].dll)
    assert rec["artifacts"] == {"signals_csv": "signals.csv", "report_csv": "report.csv"} and not (run / "commands.csv").exists()
    assert "CHK-COMMAND-RESPONSE" not in [c["check_id"] for c in rec["results"]["checks"]]       # it was given no command
    _, rec, run = _run(tmp_path, scenario, built["command_pointer"].dll)
    assert rec["artifacts"] == {"signals_csv": "signals.csv", "commands_csv": "commands.csv"} and not (run / "report.csv").exists()
    assert rec["results"]["checks"][-1]["check_id"] == "CHK-COMMAND-RESPONSE"


# ----------------------------------------------------------------------------- the run plot
@pytest.fixture
def figures(monkeypatch):
    """Captures what plot_run draws (title, y label and lines of every axes) when it closes the figure."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    seen: list[list[dict]] = []
    real_close = plt.close

    def _close(fig=None):
        if fig is not None and hasattr(fig, "axes"):
            seen.append([{"title": a.get_title(loc="left"), "ylabel": a.get_ylabel(),
                          "lines": {ln.get_label(): [float(y) for y in ln.get_ydata()] for ln in a.get_lines()}}
                         for a in fig.axes])
        return real_close(fig)

    monkeypatch.setattr(plt, "close", _close)
    return seen


def _write_run(d: Path, *, commands: dict | None, report: dict | None, n: int = 40) -> tuple[Path, dict]:
    """A minimal host run folder with a tick of 1 s. ``commands`` / ``report``: column -> list of n values for the columns
    that are not at their default (commands) or have a value (report); None writes no such file."""
    d.mkdir(parents=True)
    channels = ("cov", "cuv", "occ", "ocd", "ot", "ut")
    with open(d / "signals.csv", "w", encoding="utf-8", newline="") as fh:
        fh.write("t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,status,"
                 + ",".join(f"trip_{c}" for c in channels) + ",charge_enable,discharge_enable,fault_mask\n")
        for k in range(n):
            fh.write(f"{k},3.7,3.7,0,25,0," + ",".join("0" for _ in channels) + ",1,1,0\n")
    for name, columns, given, defaults in (("commands", COMMAND_COLUMNS, commands, COMMAND_DEFAULTS),
                                           ("report", REPORT_COLUMNS, report, [float("nan")] * 16)):
        if given is None:
            continue
        with open(d / f"{name}.csv", "w", encoding="utf-8", newline="") as fh:
            fh.write(",".join(["t", *columns]) + "\n")
            for k in range(n):
                fh.write(",".join([str(k)] + [repr(float(given[c][k] if c in given else default)) for c, default in zip(columns, defaults)]) + "\n")
    rec = {"run_id": d.name, "tier": "A", "created_utc": "2026-11-14T00:00:00+00:00",
           "scenario": {"id": "SCN-COMMAND-PLOT", "verifies": [], "expect": "no_trip", "faults": []},
           "harness": {"ts_s": 1.0}, "results": {"verdict": "INCONCLUSIVE", "basis": ["assumed"], "checks": []}}
    return d, rec


def test_the_run_plot_draws_the_commands_that_leave_their_default_and_the_report(tmp_path, figures):
    from bms_core.report.render import plot_run
    n = 40
    step = [0.0] * 25 + [1.0] * 15
    run, rec = _write_run(tmp_path / "RUN-A", n=n,
                          commands={"cmd_shutdown_request": step, "cmd_spare_10": [12.0] * 20 + [20.0] * 20},
                          report={"rpt_charge_voltage_v": [12.6] * 27 + [0.0] * 13, "rpt_discharge_limit_a": [19.44] * n,
                                  "rpt_alive_counter": [float((k + 1) % 256) for k in range(30)] + [30.0] * 10,
                                  "rpt_fault_pin": [0.0] * n, "rpt_power_mode": [0.0] * 27 + [2.0] * 13,
                                  "rpt_spare_12": [float("nan")] * 10 + [5.0] * 30})
    assert plot_run(run, rec, None)
    (fig,) = figures
    assert [a["ylabel"] for a in fig] == ["V", "A", "degC", "command", "V, A", "report", "trip", "FET"]
    command, lines, rows = fig[3], fig[4], fig[5]
    assert command["title"].startswith("what reached the pack from outside")
    assert list(command["lines"]) == ["shutdown_request", "spare_10 (12 .. 20)"]      # the others stay at their default
    assert command["lines"]["shutdown_request"] == pytest.approx(step)
    assert command["lines"]["spare_10 (12 .. 20)"] == pytest.approx([1.6] * 20 + [2.6] * 20)   # its own row, scaled to its range
    assert list(lines["lines"]) == ["charge voltage asked of a charger [V]", "discharge limit [A]"]
    assert lines["lines"]["charge voltage asked of a charger [V]"] == pytest.approx([12.6] * 27 + [0.0] * 13)
    assert list(rows["lines"]) == ["alive", "fault pin", "power mode", "spare 12 (5 .. 5)"]      # a level outside 0 .. 1
    assert rows["lines"]["alive"] == pytest.approx([1.0] * 30 + [0.0] * 10)             # 1 while the counter moves
    assert rows["lines"]["power mode"] == pytest.approx([3.2] * 27 + [4.2] * 13)        # 0 .. 2 drawn in a row of height 1
    assert "power mode: 0 run, 1 low power, 2 shut down" in rows["title"]


def test_a_run_whose_commands_stay_at_their_defaults_has_no_command_panel(tmp_path, figures):
    from bms_core.report.render import plot_run
    run, rec = _write_run(tmp_path / "RUN-B", commands={}, report=None)
    assert plot_run(run, rec, None)
    (fig,) = figures
    assert [a["ylabel"] for a in fig] == ["V", "A", "degC", "trip", "FET"]


def test_a_run_without_the_files_has_no_command_and_no_report_panel(tmp_path, figures):
    from bms_core.report.render import plot_run
    run, rec = _write_run(tmp_path / "RUN-C", commands=None, report=None)
    assert plot_run(run, rec, None)
    (fig,) = figures
    assert [a["ylabel"] for a in fig] == ["V", "A", "degC", "trip", "FET"]
    assert not [label for a in fig for label in a["lines"] if "request" in label or "limit" in label or label == "alive"]
