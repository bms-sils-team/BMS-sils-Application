"""The optional telemetry entry of the DUT interface: what the firmware has, next to what the platform judges.

Decision of the team lead of 2026-11-13: the result plots compare, per battery quantity, the value of the virtual
pack with the value the firmware sees. A DUT hands such values out through the optional entry
``void bms_dut_telemetry_v2(float values[8])`` (dut/interface/bms_dut_v2_telemetry.h). Expectations:

* the builder exports the entry when the sources define it, names it in the build record and links with the export
  file that fits the optional entries; a definition in another form is interface_failed;
* the loader asks after every tick and the run log gets eight ``fw_*`` columns; a value the firmware does not have
  is NaN; a DUT without the entry is run as before, with the log it had before;
* a host run of such a DUT writes telemetry.csv next to signals.csv (contracts/signals_csv/1, part 1.1) and names it
  in the run record; signals.csv keeps its layout;
* the run plot draws the values over the DUT inputs, with a temperature panel and a panel of the difference, and in a
  closed-loop run the state of charge the firmware has; a run without telemetry.csv has none of these lines;
* header, builder, loader and contract name the same eight values in the same order.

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
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2, TELEMETRY_COLUMNS, TELEMETRY_ENTRY_V2, TELEMETRY_NONE_BELOW

ROOT = Path(__file__).resolve().parents[2]
OK = ROOT / "tests" / "fixtures" / "team_fw" / "ok"
HEADER = ROOT / "dut" / "interface" / "bms_dut_v2_telemetry.h"
CONTRACT = ROOT / "contracts" / "signals_csv" / "1"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
PARAMS_V2 = ROOT / "dut" / "dut_params_v2.json"
SCENARIO = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0" / "SCN-OT-THR-AT-01.yaml"
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")

BODY = ("{\n    unsigned int i;\n\n    for (i = 0U; i < 8U; ++i) {\n        values[i] = -1.0e30f;\n    }\n"
        "    values[4] = 42.0f;\n}\n")
ACCEPTED = {
    "array_with_the_macro": ('#include "bms_dut_v2_telemetry.h"\n\n'
                             "void bms_dut_telemetry_v2(float values[BMS_DUT_V2_TELEMETRY_VALUES])\n" + BODY),
    "array_with_a_number": "void bms_dut_telemetry_v2(float values[8])\n" + BODY,
    "pointer": "void bms_dut_telemetry_v2(float *values)\n" + BODY,
}
REJECTED = {
    "returns_a_value": "int bms_dut_telemetry_v2(float values[8])\n{\n    values[0] = 0.0f;\n    return 0;\n}\n",
    "values_of_another_type": "void bms_dut_telemetry_v2(double values[8])\n{\n    values[0] = 0.0;\n}\n",
    "two_parameters": "void bms_dut_telemetry_v2(float values[8], int n)\n{\n    values[0] = (float)n;\n}\n",
}
STATIC = ("static void bms_dut_telemetry_v2(float values[8])\n{\n    values[0] = 0.0f;\n}\n\n"
          "float first_value(void)\n{\n    float values[8];\n\n    bms_dut_telemetry_v2(values);\n    return values[0];\n}\n")


def _build(tmp: Path, name: str, extra_source: str):
    src = tmp / f"{name}_src"
    src.mkdir()
    (src / "telemetry.c").write_text(extra_source, encoding="utf-8", newline="\n")
    return build_dut([OK / "Core" / "Src" / "team_bms_protect.c", src / "telemetry.c"], [OK / "Core" / "Inc"], tmp / name)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    tmp = tmp_path_factory.mktemp("telemetry")
    out = {name: _build(tmp, name, text) for name, text in {**ACCEPTED, **REJECTED}.items()}
    out["static"] = _build(tmp, "static", STATIC)
    return out


@pytest.fixture(scope="module")
def cfg() -> DutConfig:
    p = json.loads(PARAMS_V2.read_text(encoding="utf-8"))
    return DutConfig.from_flat(p["thresholds"], p["delays"])


# ----------------------------------------------------------------------------- header, builder, loader, contract agree
def test_the_header_the_builder_the_loader_and_the_contract_name_the_same_eight_values():
    text = db.strip_c_comments(HEADER.read_text(encoding="utf-8"))
    n = int(re.search(r"#define\s+BMS_DUT_V2_TELEMETRY_VALUES\s+(\d+)U", text).group(1))
    index = {m.group(1): int(m.group(2)) for m in re.finditer(r"#define\s+BMS_DUT_V2_TLM_(\w+)\s+(\d+)U", text)}
    assert n == 8 == len(db.TELEMETRY_NAMES) == len(TELEMETRY_COLUMNS)
    assert sorted(index.values()) == list(range(8))
    by_position = [name for name, _ in sorted(index.items(), key=lambda kv: kv[1])]
    assert by_position == ["MAX_VOLTAGE_V", "MIN_VOLTAGE_V", "CURRENT_A", "TEMPERATURE_C", "SOC_PCT", "STATUS", "SUPPLY_HOLD",
                           "SPARE"]
    assert db.TELEMETRY_NAMES == ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c", "soc_pct",
                                  "status", "supply_hold", "spare")
    assert TELEMETRY_COLUMNS == tuple("fw_" + name for name in db.TELEMETRY_NAMES)
    assert db.TELEMETRY_ENTRY == TELEMETRY_ENTRY_V2 == "bms_dut_telemetry_v2"
    none = float(re.search(r"#define\s+BMS_DUT_V2_TLM_NONE\s+\(([^)]+)f\)", text).group(1))
    assert none < TELEMETRY_NONE_BELOW < -1.0e6                 # no battery value comes near the limit
    assert re.search(r"void\s+bms_dut_telemetry_v2\s*\(\s*float\s+values\s*\[\s*BMS_DUT_V2_TELEMETRY_VALUES\s*\]\s*\)\s*;", text)

    rules = yaml.safe_load((CONTRACT / "telemetry_columns.yaml").read_text(encoding="utf-8"))
    assert rules["file"] == "telemetry.csv" and rules["optional"] is True and rules["part"] == "1.1"
    assert [c["name"] for c in rules["columns"]] == ["t", *TELEMETRY_COLUMNS] == rules["layouts"]["tier_a"]["columns"]
    assert [c.get("index") for c in rules["columns"]] == [None, *range(8)]


def test_every_optional_entry_has_its_export_file():
    listed = {key: [ln.strip() for ln in path.read_text(encoding="utf-8").split("EXPORTS", 1)[1].splitlines() if ln.strip()]
              for key, path in db.OPTIONAL_DEF_FILES.items()}
    assert listed == {(True, False): ["bms_dut_step_v2", "bms_dut_reset_v2"],
                      (False, True): ["bms_dut_step_v2", "bms_dut_telemetry_v2"],
                      (True, True): ["bms_dut_step_v2", "bms_dut_reset_v2", "bms_dut_telemetry_v2"]}


# ----------------------------------------------------------------------------- the builder
@needs_msvc
@pytest.mark.parametrize("name", sorted(ACCEPTED))
def test_a_telemetry_entry_in_the_form_of_the_header_is_exported_and_recorded(built, name):
    r = built[name]
    assert r.status == "ok" and r.ok, r.reason
    rec = r.record
    assert rec["telemetry"] == {"entry": "bms_dut_telemetry_v2", "values": list(db.TELEMETRY_NAMES)}
    assert rec["dll"]["exports"] == ["bms_dut_step_v2", "bms_dut_telemetry_v2"]
    assert rec["def_file"]["path"].endswith("tools/bms_dut_v2_telemetry.def")
    assert rec["internal_state"]["reset_entry"] is None and rec["builder"]["version"] == db.BUILDER_VERSION
    assert tuple(int(x) for x in db.BUILDER_VERSION.split(".")) >= (1, 4, 0)


@needs_msvc
@pytest.mark.parametrize("name", sorted(REJECTED))
def test_a_telemetry_entry_in_another_form_is_an_interface_failure(built, name):
    r = built[name]
    assert r.status == "interface_failed" and not r.ok and r.reason_code == db.DUT_INTERFACE
    assert "the telemetry entry must be defined as 'void bms_dut_telemetry_v2(float values[8])'" in r.reason
    assert r.dll is None or not Path(r.dll).exists()


@needs_msvc
def test_a_static_telemetry_entry_is_an_interface_failure(built):
    r = built["static"]
    assert r.status == "interface_failed" and "bms_dut_telemetry_v2 is defined static" in r.reason


# ----------------------------------------------------------------------------- the loader and the run log
@needs_msvc
def test_the_loader_asks_after_every_tick_and_a_missing_value_is_nan(built, cfg):
    dll = DutDll(built["array_with_the_macro"].dll)
    assert dll.has_telemetry
    values = dll.telemetry()
    assert len(values) == 8 and values[4] == 42.0 and all(math.isnan(v) for i, v in enumerate(values) if i != 4)
    stim = np.tile(np.array([4.0, 3.9, 0.0, 25.0]), (25, 1))
    log = run_sequence(dll, cfg, stim, ts_s=0.1)
    assert set(TELEMETRY_COLUMNS) <= set(log)
    assert np.array_equal(log["fw_soc_pct"], np.full(25, 42.0))
    for col in TELEMETRY_COLUMNS:
        if col != "fw_soc_pct":
            assert np.all(np.isnan(log[col])), col


def test_a_dut_without_the_entry_is_run_as_before(cfg):
    dll = DutDll(DEFAULT_DLL_V2)
    assert not dll.has_telemetry and dll.telemetry() is None
    log = run_sequence(dll, cfg, np.tile(np.array([4.0, 3.9, 0.0, 25.0]), (5, 1)), ts_s=0.1)
    assert not [k for k in log if k.startswith("fw_")]
    assert list(log) == ["t", "ts_s", "max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c",
                         "status", "charge_enable", "discharge_enable", "fault_mask",
                         *[f"{kind}_{ch}" for ch in ("cov", "cuv", "occ", "ocd", "ot", "ut") for kind in ("trip", "count")]]


@needs_msvc
def test_the_judged_columns_do_not_depend_on_the_telemetry_entry(built, cfg):
    """The team firmware with a telemetry entry gives the log of the same firmware without it, plus the eight columns."""
    plain = build_dut([OK / "Core" / "Src" / "team_bms_protect.c"], [OK / "Core" / "Inc"],
                      Path(built["pointer"].dll).parent.parent / "plain")
    assert plain.ok, plain.reason

    def held(n: int, vmax: float = 4.0, vmin: float = 3.9, current: float = 0.0, temperature: float = 25.0) -> list:
        return [[vmax, vmin, current, temperature]] * n

    stim = np.array(held(30) + held(60, vmax=4.3) + held(40) + held(30, current=-30.0) + held(30) + held(60, temperature=60.0)
                    + held(70) + held(60, vmin=2.4) + held(30) + [[np.nan, 3.9, 0.0, 25.0]] * 3 + held(30))
    a = run_sequence(DutDll(built["pointer"].dll), cfg, stim, ts_s=0.1)
    b = run_sequence(DutDll(plain.dll), cfg, stim, ts_s=0.1)
    assert set(a) - set(b) == set(TELEMETRY_COLUMNS)
    for col in b:
        assert np.array_equal(np.asarray(a[col]), np.asarray(b[col]), equal_nan=True), col
    assert int(np.count_nonzero(np.asarray(b["fault_mask"]))) > 50          # the sequence does reach trips


# ----------------------------------------------------------------------------- the run folder
def _csv(path: Path) -> tuple[list[str], list[list[str]]]:
    lines = path.read_text(encoding="utf-8").split("\n")
    assert lines[-1] == "" and "\r" not in path.read_text(encoding="utf-8")
    return lines[0].split(","), [ln.split(",") for ln in lines[1:-1]]


@needs_msvc
def test_a_host_run_writes_telemetry_csv_next_to_signals_csv(built, tmp_path):
    out = tmp_path / "runs"
    assert main(["run", str(SCENARIO), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2),
                 "--dll", str(built["array_with_a_number"].dll), "--out", str(out)]) == 0
    (run,) = [p for p in out.iterdir() if p.is_dir()]
    rec = json.loads((run / "run_record.json").read_text(encoding="utf-8"))
    assert rec["artifacts"] == {"signals_csv": "signals.csv", "telemetry_csv": "telemetry.csv"}
    rules = yaml.safe_load((CONTRACT / "telemetry_columns.yaml").read_text(encoding="utf-8"))
    header, rows = _csv(run / "telemetry.csv")
    assert header == rules["layouts"]["tier_a"]["columns"]
    sig_header, sig_rows = _csv(run / "signals.csv")
    signal_rules = yaml.safe_load((CONTRACT / "columns.yaml").read_text(encoding="utf-8"))
    assert sig_header == signal_rules["layouts"]["tier_a_v2"]["columns"]            # signals.csv keeps its layout
    assert len(rows) == len(sig_rows) == rec["scenario"]["ticks"] > 0
    assert [r[0] for r in rows] == [r[0] for r in sig_rows]                         # the same tick times
    soc = header.index("fw_soc_pct")
    for r in rows:
        assert len(r) == len(header) and float(r[soc]) == 42.0
        assert all(v == "nan" for i, v in enumerate(r) if i not in (0, soc)), r


def test_a_host_run_of_a_dut_without_the_entry_has_no_telemetry_csv(tmp_path):
    out = tmp_path / "runs"
    assert main(["run", str(SCENARIO), "--reqset", str(M50T), "--dut-params", str(PARAMS_V2), "--out", str(out)]) == 0
    (run,) = [p for p in out.iterdir() if p.is_dir()]
    assert json.loads((run / "run_record.json").read_text(encoding="utf-8"))["artifacts"] == {"signals_csv": "signals.csv"}
    assert sorted(p.name for p in run.iterdir()) == ["run_record.json", "signals.csv"]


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


CHANNELS = ("cov", "cuv", "occ", "ocd", "ot", "ut")


def _write_run(d: Path, *, telemetry: bool, plant: bool, n: int = 40) -> tuple[Path, dict]:
    """A minimal run folder with a tick of 1 s: the DUT sees 3.7004 V / 3.6996 V, -10.0004 A and 25 degC; the firmware has
    these values rounded to 1 mV, 1 mA and 0.1 K, and a state of charge of 60 %."""
    d.mkdir(parents=True)
    with open(d / "signals.csv", "w", encoding="utf-8", newline="") as fh:
        fh.write("t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,status,"
                 + ",".join(f"trip_{c}" for c in CHANNELS) + ",charge_enable,discharge_enable,fault_mask\n")
        for k in range(n):
            fh.write(f"{k},3.7004,3.6996,-10.0004,25,0," + ",".join("0" for _ in CHANNELS) + ",1,1,0\n")
    if telemetry:
        with open(d / "telemetry.csv", "w", encoding="utf-8", newline="") as fh:
            fh.write(",".join(["t", *TELEMETRY_COLUMNS]) + "\n")
            for k in range(n):
                fh.write(f"{k},3.7,3.7,-10.0,25.05,60.0,0.0,1.0,nan\n")
    pack = {"ns": 2, "np": 2, "cell_stage": "S5", "initial_soc": [[0.6, 0.6], [0.6, 0.6]], "temperature_c": 25.0,
            "deviation": {"capacity_pct": 0, "r0_pct": 0, "ocv_pct": 0, "rc_pct": 0, "tau_pct": 0}}
    if plant:
        with open(d / "plant.csv", "w", encoding="utf-8", newline="") as fh:
            fh.write("t,v_group_1,v_group_2,i_pack_a,i_cmd_a\n")
            for k in range(n):
                fh.write(f"{k},3.7004,3.6996,-10.0004,-10.0004\n")
        (d / "job.json").write_text(json.dumps({"id": "JOB-SCN-TEST", "pack": pack}), encoding="utf-8")
        (d / "result.json").write_text(json.dumps({"engine_status": "ok", "cell_stage": "S5", "cell_capacity_ah": 5.0}),
                                       encoding="utf-8")
    rec = {"run_id": d.name, "tier": "B" if plant else "A", "created_utc": "2026-11-13T00:00:00+00:00",
           "scenario": {"id": "SCN-TELEMETRY-PLOT", "verifies": [], "expect": "no_trip", "faults": [], "pack": pack},
           "harness": {"ts_s": 1.0}, "engine": {"engine_status": "ok", "cell_capacity_ah": 5.0},
           "results": {"verdict": "PASS", "basis": ["assumed"], "checks": []}}
    return d, rec


def _labels(fig: list[dict]) -> list[str]:
    return [label for a in fig for label in a["lines"]]


def test_the_run_plot_draws_what_the_firmware_has_over_the_dut_inputs(tmp_path, figures):
    from bms_core.report.render import plot_run
    run, rec = _write_run(tmp_path / "RUN-A", telemetry=True, plant=False)
    assert plot_run(run, rec, None)
    (fig,) = figures
    assert [a["ylabel"] for a in fig] == ["V", "A", "degC", "mV, mA, mK", "trip", "FET"]
    voltage, current, temperature, difference = fig[0]["lines"], fig[1]["lines"], fig[2]["lines"], fig[3]["lines"]
    assert set(voltage["vmax as the firmware has it"]) == {3.7} and set(voltage["vmax seen by DUT"]) == {3.7004}
    assert set(voltage["vmin as the firmware has it"]) == {3.7} and set(current["current as the firmware has it"]) == {-10.0}
    assert set(temperature["temperature seen by DUT"]) == {25.0} and set(temperature["temperature as the firmware has it"]) == {25.05}
    assert fig[3]["title"] == "value the firmware has minus the DUT input"
    assert sorted(difference) == ["current [mA]", "temperature [mK]", "vmax [mV]", "vmin [mV]"]
    assert difference["vmax [mV]"] == pytest.approx([-0.4] * 40) and difference["vmin [mV]"] == pytest.approx([0.4] * 40)
    assert difference["current [mA]"] == pytest.approx([0.4] * 40) and difference["temperature [mK]"] == pytest.approx([50.0] * 40)
    assert not [label for label in _labels(fig) if "state of charge" in label]      # no pack to compare it with


def test_the_run_plot_of_a_closed_loop_run_draws_the_state_of_charge_the_firmware_has(tmp_path, figures):
    from bms_core.report.render import plot_run
    run, rec = _write_run(tmp_path / "RUN-B", telemetry=True, plant=True)
    assert plot_run(run, rec, None)
    (fig,) = figures
    assert [a["ylabel"] for a in fig] == ["V", "A", "degC", "SOC", "mV, mA, mK", "trip", "FET"]
    soc = fig[3]["lines"]
    assert set(soc["state of charge as the firmware has it"]) == {0.6}
    derived = [values for label, values in soc.items() if label.startswith("group ")]
    assert derived and all(values[0] == pytest.approx(0.6) and values[-1] < 0.6 for values in derived)


@pytest.mark.parametrize("plant", [False, True], ids=["host run", "closed loop"])
def test_a_run_without_telemetry_csv_has_no_firmware_line(tmp_path, figures, plant):
    from bms_core.report.render import plot_run
    run, rec = _write_run(tmp_path / "RUN-C", telemetry=False, plant=plant)
    assert plot_run(run, rec, None)
    (fig,) = figures
    assert [a["ylabel"] for a in fig] == (["V", "A", "degC", "SOC", "trip", "FET"] if plant else ["V", "A", "degC", "trip", "FET"])
    assert not [label for label in _labels(fig) if "firmware" in label]
    assert list(fig[2]["lines"]) == (["pack temperature (fixed: no thermal model)", "temperature seen by DUT"] if plant
                                     else ["temperature seen by DUT"])


def test_a_telemetry_column_without_a_value_is_not_drawn(tmp_path, figures):
    """A firmware that reports only a state of charge gets no voltage, current or temperature line and no difference panel."""
    from bms_core.report.render import plot_run
    run, rec = _write_run(tmp_path / "RUN-D", telemetry=True, plant=False)
    lines = (run / "telemetry.csv").read_text(encoding="utf-8").split("\n")
    (run / "telemetry.csv").write_text("\n".join([lines[0]] + [f"{k},nan,nan,nan,nan,60.0,nan,nan,nan" for k in range(40)]) + "\n",
                                       encoding="utf-8", newline="\n")
    assert plot_run(run, rec, None)
    (fig,) = figures
    assert [a["ylabel"] for a in fig] == ["V", "A", "degC", "trip", "FET"]
    assert not [label for label in _labels(fig) if "firmware" in label]


def test_the_fet_panel_draws_the_supply_hold_pin_and_names_the_time_it_changes(tmp_path, figures):
    """A firmware that reports the level of its supply-hold pin gets it drawn below the FET permissions. When the level
    changes, the title of the panel says from what to what and when."""
    from bms_core.report.render import plot_run
    label = "supply hold as the firmware has it"
    held, rec_held = _write_run(tmp_path / "RUN-F", telemetry=True, plant=False)
    cut, rec_cut = _write_run(tmp_path / "RUN-G", telemetry=True, plant=False)
    lines = (cut / "telemetry.csv").read_text(encoding="utf-8").split("\n")
    rows = [f"{k},3.7,3.7,-10.0,25.05,60.0,{0.0 if k < 25 else 32.0},{1.0 if k < 25 else 0.0},nan" for k in range(40)]
    (cut / "telemetry.csv").write_text("\n".join([lines[0]] + rows) + "\n", encoding="utf-8", newline="\n")
    assert plot_run(held, rec_held, None) and plot_run(cut, rec_cut, None)
    fet_held, fet_cut = figures[0][-1], figures[1][-1]
    for fet in (fet_held, fet_cut):
        assert fet["ylabel"] == "FET" and list(fet["lines"]) == ["charge_enable", "discharge_enable", label]
    assert fet_held["lines"][label] == pytest.approx([-1.4] * 40) and fet_held["title"] == ""      # held throughout
    assert fet_cut["lines"][label] == pytest.approx([-1.4] * 25 + [-2.4] * 15)
    assert fet_cut["title"] == "supply hold as the firmware has it: 1 -> 0 at t = 25 s"


def test_the_temperature_panel_draws_the_columns_of_a_pack_with_a_thermal_model(tmp_path, figures):
    """plant.csv of today's pack has no temperature column, so the panel draws the one fixed temperature of the job. A
    pack that logs temperatures under the names reserved by contracts/plant_csv/1 gets them drawn instead."""
    from bms_core.report.render import plot_run
    run, rec = _write_run(tmp_path / "RUN-E", telemetry=False, plant=True)
    lines = (run / "plant.csv").read_text(encoding="utf-8").split("\n")
    rows = [lines[0] + ",temp_cell_1_1_c,temp_amb_c"] + [f"{line},{25.0 + 0.1 * k},20.0" for k, line in enumerate(lines[1:-1])]
    (run / "plant.csv").write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    assert plot_run(run, rec, None)
    (fig,) = figures
    temperature = fig[2]["lines"]
    assert list(temperature) == ["temp_amb_c", "temp_cell_1_1_c", "temperature seen by DUT"]
    assert temperature["temp_cell_1_1_c"][:2] == pytest.approx([25.0, 25.1]) and set(temperature["temp_amb_c"]) == {20.0}
