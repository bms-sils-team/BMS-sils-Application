"""The gauge IC + host MCU example with a simulated SMBus (dut/examples/gauge_host_smbus) and its defective copies.

The example has two parts. ``firmware/`` is the host MCU firmware, the code under test: a driver for the gauge and
the host application, written like firmware for an MCU, with its state in static variables and with the board
behind ``board.h``. ``sim/`` stands for the board on the PC: a virtual gauge with registers in the units of the
gauge, a simulated SMBus, and the entries of the platform contract (bms_dut_step_v2, the reset entry, the telemetry
entry, and the command and report entries).
Decisions of the team lead of 2026-11-13: the SMBus traffic is simulated, not replaced; firmware with internal
state is run as it is. Expectations:

* the folder is found by the platform's own description of a firmware folder and builds under the platform rules;
  the build record lists the variables that keep state and the reset entry;
* host and virtual gauge together behave exactly like the shipped native v2 example on every generated M50T
  scenario and on long random sequences with invalid samples;
* a gauge that stays lost for 3 s makes the host let its supply go, and so does an idle pack whose lowest cell stays
  below the shutdown voltage of the gauge (no load, no charge current, not in the first 120 s after power-on). The
  host MCU is then off until the next reset, which is why the reset entry matters, and the pack goes on with the
  gauge alone: protection state, status and fault mask as before, the FETs without the policy of the host;
* the copies in tests/fixtures/gauge_host_smbus_fw differ only in the driver of the gauge, and the oracle FAILs
  them: a missing first word of the FET command, and a wrong byte order of the status blocks;
* the telemetry entry hands out what the host read from the gauge: the pack values rounded to the units of the
  registers, limited to their range, and kept over a tick without a measurement;
* the host listens to the system the pack is built into (the command entry): it opens both FETs while the system
  wants no output and while the system controller is not heard, and after a shutdown request it opens both FETs and
  then lets its supply go. In every poll it sends a report (the report entry): what it asks of a charger, the
  current limits it grants, an alive counter, its fault output and its power mode. With the defaults of a pack that
  runs on its own none of this changes a judged output;
* a C unit test (tests/unit/test_gauge_host_smbus.c) looks at the registers, the traffic and the state of the host;
* the firmware part does not know the simulation, and the contract entries hold no protection logic.

Builds need MSVC x64 (found with vswhere or BMS_VCVARS64); without it those tests are skipped, the others run.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core.dut_build import build_and_run_unit_test, build_dut, describe_folder
from bms_core.harness_a import DutConfig, DutDll, run_sequence
from bms_core.harness_a.dll_runner import (COMMAND_COLUMNS, COMMAND_DEFAULTS, DEFAULT_DLL_V2, REPORT_COLUMNS,
                                           TELEMETRY_COLUMNS, StateV2)

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "dut" / "examples" / "gauge_host_smbus"
FIXTURES = ROOT / "tests" / "fixtures" / "gauge_host_smbus_fw"
DEFECTS = ("mfc_enable_missing", "status_byte_order")
DESCRIPTOR = ROOT / "dut" / "dut_gauge_host_smbus_example.json"
SCENARIO = EXAMPLE / "scenarios" / "SCN-EXAMPLE-IDLE-LOW-VOLTAGE-01.yaml"
UNIT_TEST = ROOT / "tests" / "unit" / "test_gauge_host_smbus.c"
FIRMWARE_SOURCES = ("firmware/gauge_drv.c", "firmware/host_app.c")
SIM_SOURCES = ("sim/sim_board.c", "sim/sim_command.c", "sim/sim_entry.c", "sim/sim_report.c", "sim/sim_telemetry.c",
               "sim/virtual_gauge.c")
SOURCES = FIRMWARE_SOURCES + SIM_SOURCES
ENTRIES = ["bms_dut_bus_lost_v2", "bms_dut_command_v2", "bms_dut_report_v2", "bms_dut_reset_v2", "bms_dut_step_v2",
           "bms_dut_telemetry_v2"]
HEADERS = ("firmware/board.h", "firmware/gauge_drv.h", "firmware/host_app.h", "sim/sim_board.h", "sim/virtual_gauge.h")
INCLUDES = ("firmware", "sim")
FIRMWARE_STATE = {"s_bus_errors": "gauge_drv.c", "s_status": "host_app.c"}
SIM_STATE = {"s_now_ms": "sim_board.c", "s_supply_hold": "sim_board.c", "s_transfers": "sim_board.c",
             "s_failed_transfers": "sim_board.c", "s_inputs": "sim_board.c", "s_report": "sim_board.c",
             "s_report_sent": "sim_board.c", "s_powered": "sim_entry.c", "s_gauge": "virtual_gauge.c"}
TEMPERATURE_REQS = {"REQ-OT-TRIP-01", "REQ-UT-TRIP-01"}
FAIL_SAFE_MASK = 0x8000003F
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


def _build(folder: Path, out: Path):
    return build_dut([folder / s for s in SOURCES], [folder / d for d in INCLUDES], out)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    root = tmp_path_factory.mktemp("gauge_host_smbus")
    out = {"example": _build(EXAMPLE, root / "example")}
    out.update({name: _build(FIXTURES / name, root / name) for name in DEFECTS})
    return out


@pytest.fixture(scope="module")
def reference_dll(tmp_path_factory) -> Path:
    """The shipped v2 example DLL when it is built, else the example built from dut/examples/protection_v2."""
    if DEFAULT_DLL_V2.exists():
        return DEFAULT_DLL_V2
    r = build_dut([ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"], [ROOT / "dut" / "interface"],
                  tmp_path_factory.mktemp("example_v2"))
    assert r.ok, r.reason
    return r.dll


@pytest.fixture(scope="module")
def m50t():
    """Requirement set, the DUT configuration derived from it, and all generated Tier A scenarios (3S4P, 25 degC)."""
    from bms_core.dut_config import derive_dut_config
    from bms_core.generator import generate
    from bms_core.requirements import load_requirement_set, oracle_view
    rs = load_requirement_set(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml")
    cfg_dict = derive_dut_config(rs, temperature_c=25.0, np_cells=4)
    cfg = DutConfig.from_flat(cfg_dict["thresholds"], cfg_dict["delays"])
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="A")]
    reqs += [oracle_view(rs.by_id("REQ-FS-INPUT-01"))]
    specs = generate(reqs)
    assert len(specs) == 174
    return rs, cfg, {r.id: oracle_view(r) for r in rs.requirements}, specs, cfg_dict["thresholds"]


def _same_logs(a: dict, b: dict, what) -> None:
    """Every column of the native example ``b`` is equal in ``a``; ``a`` has the columns of its optional entries
    besides (telemetry, commands, report)."""
    assert set(a) - set(b) == set(TELEMETRY_COLUMNS + COMMAND_COLUMNS + REPORT_COLUMNS) and set(b) <= set(a), what
    for col in b:
        assert np.array_equal(np.asarray(a[col]), np.asarray(b[col]), equal_nan=True), (what, col)


def _code(path: Path) -> str:
    return db.strip_c_comments(path.read_text(encoding="utf-8"))


def _define(rel: str, name: str) -> int:
    """An integer #define of the example: a number with an optional U or L suffix, or (1UL << n)."""
    m = re.search(rf"^[ \t]*#define[ \t]+{name}[ \t]+(?:\(1UL << (\d+)\)|(\d+)[UL]*)[ \t]*$", _code(EXAMPLE / rel), flags=re.M)
    assert m, (rel, name)
    return 1 << int(m.group(1)) if m.group(1) else int(m.group(2))


POLL_MS = _define("firmware/host_app.h", "HOST_POLL_PERIOD_MS")
GRACE_TICKS = _define("firmware/host_app.h", "HOST_BOOT_GRACE_MS") // POLL_MS            # 1200: no cut in these polls
HOLD_TICKS = _define("firmware/host_app.h", "HOST_LOW_VOLTAGE_HOLD_MS") // POLL_MS       # 20: the cut comes this many polls
#                                                                                          after the first one at low voltage
FLAG_NO_GAUGE_DATA = _define("firmware/host_app.h", "HOST_FLAG_NO_GAUGE_DATA")
FLAG_TEMPERATURE = _define("firmware/host_app.h", "HOST_FLAG_TEMPERATURE")
FLAG_GAUGE_LOST = _define("firmware/host_app.h", "HOST_FLAG_GAUGE_LOST")
FLAG_LOW_VOLTAGE_CUT = _define("firmware/host_app.h", "HOST_FLAG_LOW_VOLTAGE_CUT")


def _includes(path: Path) -> set[str]:
    """The headers a file includes. The quoted names must survive, so the string literals are kept."""
    code = db.strip_c_comments(path.read_text(encoding="utf-8"), keep_literals=True)
    found = set(re.findall(r'^[ \t]*#[ \t]*include[ \t]*[<"]([^>"]+)[>"]', code, flags=re.M))
    assert found, path                                       # every file of the example includes something
    return found


# ----------------------------------------------------------------------------- the folder and the build
def test_the_platform_describes_the_folder_as_eight_sources_and_two_include_folders():
    d = describe_folder(EXAMPLE)
    assert [Path(s).relative_to(EXAMPLE).as_posix() for s in d["sources"]] == list(SOURCES)
    assert [Path(s).relative_to(EXAMPLE).as_posix() for s in d["include_dirs"]] == list(INCLUDES)
    assert d["entry"] == "bms_dut_step_v2" and d["entry_defined"] and d["notes"] == []
    assert [Path(e["path"]).name for e in d["entry_definitions"]] == ["sim_entry.c"]
    files = {p.relative_to(EXAMPLE).as_posix() for p in EXAMPLE.rglob("*") if p.is_file()}
    assert files == set(SOURCES + HEADERS) | {"README.md", "long_runs/LONG-EXAMPLE-IDLE-PACK-01.yaml"} | {
        s.relative_to(EXAMPLE).as_posix() for s in (SCENARIO, SCENARIO_SHUTDOWN, SCENARIO_CLOSED_LOOP)}


def test_the_descriptor_for_the_closed_loop_names_the_example():
    d = json.loads(DESCRIPTOR.read_text(encoding="utf-8"))
    assert d["entry"] == "bms_dut_step_v2"
    assert d["sources"] == [f"dut/examples/gauge_host_smbus/{s}" for s in SOURCES]
    assert d["include_dirs"] == [f"dut/examples/gauge_host_smbus/{i}" for i in INCLUDES] + ["dut/interface"]
    for rel in d["sources"] + d["include_dirs"]:
        assert (ROOT / rel).exists(), rel


@needs_msvc
def test_the_example_and_its_defective_copies_build_under_the_platform_rules(built):
    for name, r in built.items():
        assert r.status == "ok" and r.ok, (name, r.reason)
        dll = DutDll(r.dll)
        assert dll.interface == "v2" and dll.record_status == "ok", name
        assert sorted(db.pe_info(r.dll)[1]) == ENTRIES, name
        assert dll.has_telemetry and r.record["telemetry"]["entry"] == "bms_dut_telemetry_v2", name
        assert dll.has_command and r.record["command"] == {"entry": "bms_dut_command_v2", "values": list(db.COMMAND_NAMES)}, name
        assert dll.has_report and r.record["report"] == {"entry": "bms_dut_report_v2", "values": list(db.REPORT_NAMES)}, name
        assert r.record["def_file"]["generated"] is True, name       # the export file written for this build


@needs_msvc
def test_the_build_record_lists_the_state_of_the_firmware_and_of_the_simulation_and_the_reset_entry(built):
    state = DutDll(built["example"].dll).internal_state
    assert state["analysed"] is True and state["reset_entry"] == "bms_dut_reset_v2"
    found = {o["name"]: o["source"] for o in state["objects"]}
    assert found == {**FIRMWARE_STATE, **SIM_STATE}            # the constant tables are not listed
    note = db.internal_state_note(state, where="host")
    assert "11 static or global variables" in note and "reset entry bms_dut_reset_v2" in note


# ----------------------------------------------------------------------------- behaviour of the example
@needs_msvc
def test_the_example_behaves_like_the_native_v2_example_on_every_generated_scenario(built, reference_dll, m50t):
    from bms_core.scenarios import realise_tier_a
    rs, cfg, req_by_id, specs, _ = m50t
    example, native = DutDll(built["example"].dll), DutDll(reference_dll)
    for spec in specs:
        stim = realise_tier_a(spec, req_by_id)
        _same_logs(run_sequence(example, cfg, stim, ts_s=rs.ts_s), run_sequence(native, cfg, stim, ts_s=rs.ts_s), spec.id)


@needs_msvc
def test_the_suite_judges_the_example_like_the_native_v2_example(built, m50t):
    from bms_core.evidence import run_suite
    rs, cfg, _, specs, _ = m50t
    verdicts = [r.verdict for r in run_suite(specs, rs, cfg, built["example"].dll).results]
    assert (verdicts.count("PASS"), verdicts.count("INCONCLUSIVE"), verdicts.count("FAIL")) == (167, 7, 0)


def _random_sequence(rng: np.random.Generator, cfg_flat: list, n: int) -> np.ndarray:
    """Dwell segments that sit around the trip and recovery thresholds, with invalid samples in between. A segment
    of invalid samples lasts less than 2.5 s and is followed by a valid one, so the gauge is never lost for the 3 s
    after which the host lets its supply go (that case has its own test)."""
    thr = np.asarray(cfg_flat, dtype=np.float64).reshape(6, 2)          # [channel][trip, recovery]
    levels_vmax = [thr[0, 0] - 0.15, thr[0, 1], thr[0, 0] - 1e-4, thr[0, 0], thr[0, 0] + 0.02]
    levels_vmin = [thr[1, 0] + 0.6, thr[1, 1], thr[1, 0] + 1e-4, thr[1, 0], thr[1, 0] - 0.05]
    levels_i = [0.0, thr[2, 1], thr[2, 0], thr[2, 0] + 1.0, thr[3, 1], thr[3, 0], thr[3, 0] - 1.0, 0.5, -0.5]
    levels_t = [25.0, thr[4, 1], thr[4, 0], thr[4, 0] + 2.0, thr[5, 1], thr[5, 0], thr[5, 0] - 2.0]
    rows: list = []
    last_was_invalid = False
    while len(rows) < n:
        row = [rng.choice(levels_vmax), rng.choice(levels_vmin), rng.choice(levels_i), rng.choice(levels_t)]
        kind = int(rng.integers(0, 40))
        invalid = kind <= 4 and not last_was_invalid
        if invalid:
            if kind == 0:
                row[int(rng.integers(0, 4))] = np.nan                   # no measurement
            elif kind == 1:
                row[0], row[1] = row[1] - 0.5, row[0]                   # max below min
            elif kind == 2:
                row[3] = float(rng.choice([-150.0, 250.0]))             # temperature out of range
            elif kind == 3:
                row[int(rng.integers(0, 2))] = -0.1                     # negative voltage
            else:
                row[int(rng.integers(0, 4))] = float(rng.choice([np.inf, -np.inf]))
        rows += [row] * int(rng.integers(1, 25 if invalid else 90))
        last_was_invalid = invalid
    return np.asarray(rows[:n], dtype=np.float64)


@needs_msvc
def test_the_example_matches_the_native_v2_example_on_random_sequences(built, reference_dll, m50t):
    """Every run is shorter than the 120 s after power-on in which the host does not cut its supply at low voltage.
    The sequences dwell below the shutdown voltage of the gauge without a load, so a longer run ends with the host
    off, and a pack without its host is not what the native example models (the next test)."""
    rs, cfg, _, _, flat = m50t
    example, native = DutDll(built["example"].dll), DutDll(reference_dll)
    seen = {"trip": 0, "invalid": 0}
    n = 1000
    assert n < GRACE_TICKS
    for seed in range(32):
        stim = _random_sequence(np.random.default_rng(2000 + seed), flat, n)
        a = run_sequence(example, cfg, stim, ts_s=rs.ts_s)
        _same_logs(a, run_sequence(native, cfg, stim, ts_s=rs.ts_s), f"seed {seed}")
        assert set(np.asarray(a["fw_supply_hold"]).tolist()) == {1.0}, seed
        seen["trip"] += int(np.count_nonzero(np.asarray(a["fault_mask"]) & 0x3F))
        seen["invalid"] += int(np.count_nonzero(np.asarray(a["status"]) < 0))
    assert seen["trip"] > 10000 and seen["invalid"] > 1000, seen     # the sequences do reach trips and invalid ticks


@needs_msvc
def test_on_a_long_random_sequence_the_outputs_after_the_cut_are_those_of_the_gauge_alone(built, reference_dll, m50t):
    """In each of these sequences the host lets its supply go at some tick after the first 120 s. Up to and including
    that tick every output is that of the native example. After it the host MCU is off: status, fault mask and the
    protection state are still those of the native example, because they are the gauge's, and the FETs follow the
    gauge alone: a temperature fault opens only the FET of the direction in use, and an emergency shutdown the host
    had asked for in its last poll stays, because nobody is left to release it."""
    rs, cfg, _, _, flat = m50t
    example, native = DutDll(built["example"].dll), DutDll(reference_dll)
    fets = ("charge_enable", "discharge_enable")
    differing = 0
    for seed in range(8):
        stim = _random_sequence(np.random.default_rng(2000 + seed), flat, 4000)
        a, b = run_sequence(example, cfg, stim, ts_s=rs.ts_s), run_sequence(native, cfg, stim, ts_s=rs.ts_s)
        hold = np.asarray(a["fw_supply_hold"])
        assert hold[0] == 1 and hold[-1] == 0, seed
        k = int(np.flatnonzero(hold == 0)[0])                                   # the tick of the cut
        assert k >= GRACE_TICKS - 1 + HOLD_TICKS and set(hold[k:].tolist()) == {0.0}, (seed, k)
        assert int(a["fw_status"][k]) & FLAG_LOW_VOLTAGE_CUT and set(a["fw_spare"][k:].tolist()) == {k + 1.0}, (seed, k)
        for col in b:
            x, y = np.atleast_1d(a[col]), np.atleast_1d(b[col])              # the log also has one number, the tick time
            upto = k + 1 if col in fets else len(x)
            assert np.array_equal(x[:upto], y[:upto], equal_nan=True), (seed, col)

        def after(name: str) -> np.ndarray:
            return np.asarray(a[name])[k + 1:] != 0

        valid = np.asarray(a["status"])[k + 1:] == 0
        charging = stim[k + 1:, 2].astype(np.float32) > 0
        temperature_fault = after("trip_ot") | after("trip_ut")
        shutdown = bool(int(a["fw_status"][k]) & FLAG_TEMPERATURE)               # asked for in the poll of the cut
        charge = valid & ~after("trip_cov") & ~after("trip_occ") & ~(temperature_fault & charging) & (not shutdown)
        discharge = valid & ~after("trip_cuv") & ~after("trip_ocd") & ~(temperature_fault & ~charging) & (not shutdown)
        assert np.array_equal(after("charge_enable"), charge), seed
        assert np.array_equal(after("discharge_enable"), discharge), seed
        differing += sum(int(np.count_nonzero(np.asarray(a[col]) != np.asarray(b[col]))) for col in fets)
    assert differing > 1000                                          # and that is not what the native example does


def _with_a_lost_gauge(n_lost: int) -> np.ndarray:
    """20 normal ticks, n_lost ticks without a measurement, 60 normal ticks."""
    stim = np.tile(np.array([4.0, 3.9, 0.0, 25.0]), (20 + n_lost + 60, 1))
    stim[20:20 + n_lost, 0] = np.nan
    return stim


@needs_msvc
def test_a_gauge_lost_for_three_seconds_stops_the_host_until_the_next_reset(built, reference_dll, m50t):
    rs, cfg, _, _, _ = m50t
    example, native = DutDll(built["example"].dll), DutDll(reference_dll)

    short = _with_a_lost_gauge(29)                         # 2.9 s: the host goes on, as the native example does
    _same_logs(run_sequence(example, cfg, short, ts_s=rs.ts_s), run_sequence(native, cfg, short, ts_s=rs.ts_s), "2.9 s")

    long = _with_a_lost_gauge(30)                          # 3.0 s: the host lets its supply go in the last of these ticks
    a, b = run_sequence(example, cfg, long, ts_s=rs.ts_s), run_sequence(native, cfg, long, ts_s=rs.ts_s)
    assert a["fw_supply_hold"].tolist() == [1.0] * 49 + [0.0] * 61
    assert set(a["fw_status"][49:].tolist()) == {float(FLAG_NO_GAUGE_DATA | FLAG_GAUGE_LOST)}      # as of its last poll
    assert set(a["fw_spare"][49:].tolist()) == {50.0}                           # the host firmware no longer runs
    assert set(np.asarray(a["fault_mask"][20:50]).tolist()) == {FAIL_SAFE_MASK}
    # The pack goes on with the gauge alone. Protection state, status and fault mask are the gauge's, as before ...
    for col in b:
        if col != "charge_enable":
            assert np.array_equal(np.asarray(a[col]), np.asarray(b[col]), equal_nan=True), col
    # ... but nobody adds the policy of the host. After its safe state the gauge counts every protection as tripped
    # until it has recovered. The temperature protections take 50 ticks, and with a host both FETs are off that long.
    # The gauge alone blocks only the direction in use, so charging is open once over-voltage has recovered (20 ticks).
    differs = np.flatnonzero(np.asarray(a["charge_enable"]) != np.asarray(b["charge_enable"]))
    assert differs.tolist() == list(range(50 + 19, 50 + 49)) and set(np.asarray(a["charge_enable"])[differs].tolist()) == {1}

    normal = np.tile(np.array([4.0, 3.9, 0.0, 25.0]), (30, 1))
    # the next run of the platform starts with the reset entry: the board is powered on again
    _same_logs(run_sequence(example, cfg, normal, ts_s=rs.ts_s), run_sequence(native, cfg, normal, ts_s=rs.ts_s), "after reset")
    # without the reset entry the host is still off in the next run: an over-temperature is then handled by the gauge alone
    hot = np.tile(np.array([4.0, 3.9, 0.0, 60.0]), (60, 1))
    run_sequence(example, cfg, long, ts_s=rs.ts_s)
    stale = run_sequence(example, cfg, hot, ts_s=rs.ts_s, initial_state=StateV2())
    fresh = run_sequence(example, cfg, hot, ts_s=rs.ts_s)
    assert set(stale["fw_supply_hold"].tolist()) == {0.0} and set(stale["fw_spare"].tolist()) == {50.0}
    assert set(fresh["fw_supply_hold"].tolist()) == {1.0} and fresh["fw_spare"].tolist() == list(range(1, 61))
    for log in (stale, fresh):
        assert np.asarray(log["fault_mask"]).tolist() == [0] * 49 + [0x10] * 11            # over-temperature in the 50th tick
        assert np.asarray(log["discharge_enable"]).tolist() == [1] * 49 + [0] * 11
    assert np.asarray(fresh["charge_enable"]).tolist() == [1] * 49 + [0] * 11              # the host shuts both FETs
    assert np.asarray(stale["charge_enable"]).tolist() == [1] * 60                         # without it the other one stays on


# ----------------------------------------------------------------------------- the idle pack at low voltage
def _currents(*parts) -> np.ndarray:
    """Ticks of a pack at 3.7 V and 25 degC with these currents: (current_a, ticks), ..."""
    return np.vstack([np.tile(np.array([3.7, 3.7, current_a, 25.0]), (n, 1)) for current_a, n in parts])


@needs_msvc
def test_the_gauge_takes_a_recovery_threshold_on_the_other_side_of_zero_and_recovers_as_its_ic_does(built, reference_dll, m50t):
    """The IC releases an over-current protection at or below (OCC) or at or above (OCD) its recovery threshold, and
    the defaults of the manual are -200 mA and 200 mA (17.10.6.1, 17.10.9.1): a current in the other direction. With
    these two thresholds in the M50T settings the gauge runs; a tripped OCC stays through a charge current below the
    1 A of the requirement set and is released by a discharge current, and a tripped OCD the other way round. The
    native example keeps to the contract, which names the recovery threshold of OCD as at or below 0, and answers
    the same settings with its fail-safe in every tick."""
    rs, cfg, _, _, thresholds = m50t
    delays = cfg.as_flat()[1]
    thr = list(thresholds)
    thr[5], thr[7] = -0.2, 0.2
    reverse = DutConfig.from_flat(thr, delays)
    n_occ, m_occ, n_ocd, m_ocd = delays[4], delays[5], delays[6], delays[7]
    stim = _currents((13.0, n_occ), (0.5, 3 * m_occ), (-0.5, m_occ), (-27.0, n_ocd), (-0.5, 3 * m_ocd), (0.5, m_ocd))
    a = run_sequence(DutDll(built["example"].dll), reverse, stim, ts_s=rs.ts_s)
    assert set(np.asarray(a["status"]).tolist()) == {0}
    # OCC trips on its last tick of 13 A, stays through the 0.5 A of charge and is released on the last tick of discharge
    occ = [1] * (n_occ - 1) + [0] * (1 + 3 * m_occ + m_occ - 1) + [1]
    assert a["charge_enable"].tolist() == occ + [1] * (len(stim) - len(occ))
    # OCD the other way round: it stays through the 0.5 A of discharge and is released on the last tick of charge
    ocd = [1] * (n_ocd - 1) + [0] * (1 + 3 * m_ocd + m_ocd - 1) + [1]
    assert a["discharge_enable"].tolist() == [1] * len(occ) + ocd
    assert a["trip_occ"].tolist() == [1 - x for x in a["charge_enable"].tolist()]
    assert a["trip_ocd"].tolist() == [1 - x for x in a["discharge_enable"].tolist()]
    # with the recovery thresholds of the requirement set (1 A and -1 A) the first current after a trip releases it
    b = run_sequence(DutDll(built["example"].dll), cfg, stim, ts_s=rs.ts_s)
    assert b["charge_enable"].tolist() == [1] * (n_occ - 1) + [0] * m_occ + [1] * (len(stim) - n_occ - m_occ + 1)
    assert b["discharge_enable"].tolist() == [1] * (len(occ) + n_ocd - 1) + [0] * m_ocd + [1] * (3 * m_ocd + 1)
    native = run_sequence(DutDll(reference_dll), reverse, stim, ts_s=rs.ts_s)
    assert set(np.asarray(native["status"]).tolist()) == {-1} and set(np.asarray(native["fault_mask"]).tolist()) == {FAIL_SAFE_MASK}


def _idle(min_voltage_v: float, current_a: float, n: int) -> np.ndarray:
    """n ticks of a pack nobody uses: 3.0 V on the highest cell, 25 degC."""
    return np.tile(np.array([3.0, min_voltage_v, current_a, 25.0]), (n, 1))


@needs_msvc
def test_an_idle_pack_at_low_voltage_makes_the_host_let_its_supply_go(built, reference_dll, m50t):
    """130 s at 2.75 V on the lowest cell, then 2.69 V, below the shutdown voltage of the gauge; the pack current is
    the 40 mA the board itself draws. 2.0 s later the host lets its supply go. No protection is involved, so the
    judged outputs are those of the native example in every tick."""
    rs, cfg, _, _, _ = m50t
    stim = np.vstack([_idle(2.75, -0.04, 1300), _idle(2.69, -0.04, 100)])
    a = run_sequence(DutDll(built["example"].dll), cfg, stim, ts_s=rs.ts_s)
    _same_logs(a, run_sequence(DutDll(reference_dll), cfg, stim, ts_s=rs.ts_s), "idle pack")
    assert set(np.asarray(a["fault_mask"]).tolist()) == {0} and set(np.asarray(a["discharge_enable"]).tolist()) == {1}
    cut = 1300 + HOLD_TICKS
    assert a["fw_supply_hold"].tolist() == [1.0] * cut + [0.0] * (len(stim) - cut)
    assert a["t"][cut] == pytest.approx(132.0)
    assert set(a["fw_status"][:cut].tolist()) == {0.0} and set(a["fw_status"][cut:].tolist()) == {float(FLAG_LOW_VOLTAGE_CUT)}
    assert a["fw_spare"][:cut + 1].tolist() == list(range(1, cut + 2))          # the host polls up to the tick of the cut
    assert set(a["fw_spare"][cut:].tolist()) == {cut + 1.0}                     # and no more after it


@needs_msvc
@pytest.mark.parametrize("min_voltage_v, current_a, cut", [
    (2.69, -0.04, True),                                    # the 40 mA of the board itself
    (2.69, -0.499, True), (2.69, -0.5, False),              # under load from 500 mA on
    (2.69, 0.199, True), (2.69, 0.2, False),                # being charged from 200 mA on
    (2.699, 0.0, True), (2.7, 0.0, False),                  # the register of the lowest cell is below 2700 mV
])
def test_the_host_cuts_its_supply_only_at_low_voltage_without_a_load_and_without_charging(built, m50t, min_voltage_v,
                                                                                         current_a, cut):
    """The condition holds from power-on. The host does not count in the first 120 s, and cuts 2.0 s after them."""
    rs, cfg, _, _, _ = m50t
    log = run_sequence(DutDll(built["example"].dll), cfg, _idle(min_voltage_v, current_a, GRACE_TICKS + 300), ts_s=rs.ts_s)
    hold = log["fw_supply_hold"].tolist()
    first_low = GRACE_TICKS - 1 + HOLD_TICKS
    assert hold == ([1.0] * first_low + [0.0] * (len(hold) - first_low) if cut else [1.0] * len(hold))
    assert set(np.asarray(log["status"]).tolist()) == {0} and set(np.asarray(log["fault_mask"]).tolist()) == {0}


def test_the_scenario_of_the_idle_pack_is_a_tier_a_scenario_of_the_contract(m50t):
    import jsonschema
    import yaml
    from bms_core.scenarios import ScenarioSpec, realise_tier_a
    schema = json.loads((ROOT / "contracts" / "scenario" / "1" / "scenario.schema.json").read_text(encoding="utf-8"))
    jsonschema.validators.validator_for(schema)(schema).validate(yaml.safe_load(SCENARIO.read_text(encoding="utf-8")))
    spec = ScenarioSpec.load(SCENARIO)
    assert (spec.id, spec.tier, spec.expect, spec.verifies) == (SCENARIO.stem, "A", "no_trip", ["REQ-CUV-TRIP-01"])
    stim = realise_tier_a(spec, m50t[2])
    assert stim.shape == (1400, 4)
    assert np.array_equal(stim[:1300], np.tile([2.8, 2.75, -0.04, 25.0], (1300, 1)))
    assert np.array_equal(stim[1300:], np.tile([2.8, 2.69, -0.04, 25.0], (100, 1)))


@needs_msvc
def test_a_host_run_of_that_scenario_passes_and_its_telemetry_shows_the_cut(built, tmp_path):
    from bms_core.cli import main
    out = tmp_path / "runs"
    assert main(["run", str(SCENARIO), "--reqset", str(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"),
                 "--dut-params", str(ROOT / "dut" / "dut_params_v2.json"), "--dll", str(built["example"].dll),
                 "--out", str(out)]) == 0
    (run,) = [p for p in out.iterdir() if p.is_dir()]
    rec = json.loads((run / "run_record.json").read_text(encoding="utf-8"))
    assert rec["results"]["verdict"] == "PASS" and rec["scenario"]["ticks"] == 1400
    assert rec["artifacts"] == {"signals_csv": "signals.csv", "telemetry_csv": "telemetry.csv", "commands_csv": "commands.csv",
                                "report_csv": "report.csv"}
    assert "CHK-COMMAND-RESPONSE" not in {c["check_id"] for c in rec["results"]["checks"]}     # the scenario sets no command
    with open(run / "telemetry.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    low = [float(r["t"]) for r in rows if float(r["fw_supply_hold"]) == 0.0]
    assert len(rows) == 1400 and len(low) == 80 and low[0] == pytest.approx(132.0)
    assert {float(r["fw_status"]) for r in rows if float(r["t"]) > 131.95} == {float(FLAG_LOW_VOLTAGE_CUT)}


def test_the_days_of_the_readme_follow_from_the_table_and_the_capacity_of_the_gauge():
    """The README says how long a pack at 50 % takes to reach the shutdown voltage with the 40 mA of its board. It is a
    calculation with the open-circuit-voltage table and the design capacity of the virtual gauge."""
    code = _code(EXAMPLE / "sim" / "virtual_gauge.c")

    def table(name: str) -> list[int]:
        return [int(x.strip().rstrip("U")) for x in re.search(rf"{name}\[OCV_POINTS\]\s*=\s*\{{([^}}]*)\}}", code).group(1).split(",")]

    permille, mv = table("OCV_SOC_PERMILLE"), table("OCV_MV")
    shutdown_mv = _define("sim/virtual_gauge.h", "VGAUGE_SHUTDOWN_VOLTAGE_MV")
    k = max(i for i in range(len(mv)) if mv[i] <= shutdown_mv)
    soc_pct = (permille[k] + (permille[k + 1] - permille[k]) * (shutdown_mv - mv[k]) / (mv[k + 1] - mv[k])) / 10.0
    capacity_ah = _define("sim/virtual_gauge.h", "VGAUGE_DESIGN_CAPACITY_MAH") / 1000.0
    days = (50.0 - soc_pct) / 100.0 * capacity_ah / 0.040 / 24.0
    mv_per_minute = (mv[k + 1] - mv[k]) / ((permille[k + 1] - permille[k]) / 10.0) * (0.040 / capacity_ah * 100.0 / 60.0)
    readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
    assert f"{soc_pct:.2f} %" in readme and f"{days:.1f} days" in readme and f"{mv_per_minute:.1f} mV per minute" in readme
    assert (f"{soc_pct:.2f}", f"{days:.1f}", f"{mv_per_minute:.1f}") == ("0.07", "10.1", "0.5")


# ----------------------------------------------------------------------------- the system: commands and reports
FLAG_OUTPUT_NOT_WANTED = _define("firmware/host_app.h", "HOST_FLAG_OUTPUT_NOT_WANTED")
FLAG_SYSTEM_LOST = _define("firmware/host_app.h", "HOST_FLAG_SYSTEM_LOST")
FLAG_SHUTDOWN_REQUEST = _define("firmware/host_app.h", "HOST_FLAG_SHUTDOWN_REQUEST")
SYSTEM_LOST_TICKS = _define("firmware/host_app.h", "HOST_SYSTEM_LOST_MS") // POLL_MS                     # 20
SHUTDOWN_POLLS = _define("firmware/host_app.h", "HOST_SHUTDOWN_REQUEST_POLLS")                           # 3
CHARGER_V = _define("firmware/host_app.h", "HOST_CHARGE_VOLTAGE_MV") / 1000.0                            # 12.6
CHARGER_A = _define("firmware/host_app.h", "HOST_CHARGE_CURRENT_MA") / 1000.0                            # 3.888
CHARGE_LIMIT_A = _define("firmware/host_app.h", "HOST_CHARGE_LIMIT_MA") / 1000.0                         # 9.72
DISCHARGE_LIMIT_A = _define("firmware/host_app.h", "HOST_DISCHARGE_LIMIT_MA") / 1000.0                   # 19.44
SCENARIO_SHUTDOWN = EXAMPLE / "scenarios" / "SCN-EXAMPLE-SHUTDOWN-REQUEST-01.yaml"
SCENARIO_CLOSED_LOOP = EXAMPLE / "scenarios" / "SCN-EXAMPLE-CL-SHUTDOWN-REQUEST-01.yaml"      # tests/python/test_tier_b_commands.py


def _normal(n: int) -> np.ndarray:
    return np.tile(np.array([4.0, 3.9, 0.0, 25.0]), (n, 1))


def _commands(n: int, **changes) -> np.ndarray:
    """The (n, 16) command table of a pack that runs on its own, with name=(first tick, tick after the last, value)."""
    table = np.tile(np.asarray(COMMAND_DEFAULTS, dtype=np.float64), (n, 1))
    for name, (k0, k1, value) in changes.items():
        table[k0:k1, COMMAND_COLUMNS.index("cmd_" + name)] = value
    return table


def _report(log: dict, name: str) -> np.ndarray:
    return np.asarray(log["rpt_" + name], dtype=np.float64)


def _levels(values, on, off, k0: int, k1: int, n: int) -> bool:
    """``values`` is ``on`` on every tick but k0 .. k1 - 1, where it is ``off``."""
    expected = np.full(n, on, dtype=np.float64)
    expected[k0:k1] = off
    return bool(np.allclose(np.asarray(values, dtype=np.float64), expected, atol=1e-6, equal_nan=True))


@needs_msvc
def test_a_pack_that_runs_on_its_own_reports_what_it_asks_and_grants(built, reference_dll, m50t):
    rs, cfg, _, _, _ = m50t
    n = 300
    log = run_sequence(DutDll(built["example"].dll), cfg, _normal(n), ts_s=rs.ts_s)
    _same_logs(log, run_sequence(DutDll(reference_dll), cfg, _normal(n), ts_s=rs.ts_s), "defaults")
    for column, default in zip(COMMAND_COLUMNS, COMMAND_DEFAULTS):          # the platform gave the defaults in every tick
        assert np.array_equal(np.asarray(log[column]), np.full(n, default), equal_nan=True), column
    assert np.allclose(_report(log, "charge_voltage_v"), CHARGER_V) and np.allclose(_report(log, "charge_current_a"), CHARGER_A)
    assert np.allclose(_report(log, "charge_limit_a"), CHARGE_LIMIT_A)
    assert np.allclose(_report(log, "discharge_limit_a"), DISCHARGE_LIMIT_A)
    assert (CHARGER_V, CHARGER_A, CHARGE_LIMIT_A, DISCHARGE_LIMIT_A) == (12.6, 3.888, 9.72, 19.44)
    assert set(_report(log, "fault_pin").tolist()) == {0.0} and set(_report(log, "power_mode").tolist()) == {0.0}
    assert _report(log, "alive_counter").tolist() == [float((k + 1) % 256) for k in range(n)]      # one more per report, 8 bits
    for name in ("heater_drive", "fan_drive", "balancing_active", "spare_10", "spare_15"):          # not in this example
        assert np.all(np.isnan(_report(log, name))), name
    assert set(log["fw_status"].tolist()) == {0.0}


@needs_msvc
def test_the_host_opens_both_fets_while_the_system_wants_no_output(built, m50t):
    rs, cfg, _, _, _ = m50t
    n = 120
    dll = DutDll(built["example"].dll)
    off = run_sequence(dll, cfg, _normal(n), ts_s=rs.ts_s,
                       commands=_commands(n, charge_request=(30, 60, 0.0), discharge_request=(30, 60, 0.0)))
    for fet in ("charge_enable", "discharge_enable"):
        assert _levels(off[fet], 1, 0, 30, 60, n), fet                      # in the same tick, and back in the same tick
    assert _levels(off["fw_status"], 0, FLAG_OUTPUT_NOT_WANTED, 30, 60, n)
    assert _levels(_report(off, "charge_limit_a"), CHARGE_LIMIT_A, 0, 30, 60, n)
    assert _levels(_report(off, "discharge_limit_a"), DISCHARGE_LIMIT_A, 0, 30, 60, n)
    assert set(np.asarray(off["status"]).tolist()) == {0} and set(np.asarray(off["fault_mask"]).tolist()) == {0}
    assert set(_report(off, "fault_pin").tolist()) == {0.0}                 # a request is no fault

    # one direction alone: through the gauge the host can only switch both FETs, so the output stays on, and the host
    # asks no charge of a charger and grants no charge current
    one = run_sequence(dll, cfg, _normal(n), ts_s=rs.ts_s, commands=_commands(n, charge_request=(30, 60, 0.0)))
    assert set(np.asarray(one["charge_enable"]).tolist()) == {1} and set(np.asarray(one["discharge_enable"]).tolist()) == {1}
    assert _levels(_report(one, "charge_voltage_v"), CHARGER_V, 0, 30, 60, n)
    assert _levels(_report(one, "charge_current_a"), CHARGER_A, 0, 30, 60, n)
    assert _levels(_report(one, "charge_limit_a"), CHARGE_LIMIT_A, 0, 30, 60, n)
    assert np.allclose(_report(one, "discharge_limit_a"), DISCHARGE_LIMIT_A) and set(one["fw_status"].tolist()) == {0.0}


@needs_msvc
def test_a_system_controller_that_is_not_heard_for_two_seconds_makes_the_host_open_both_fets(built, m50t):
    rs, cfg, _, _, _ = m50t
    n = 120
    dll = DutDll(built["example"].dll)
    short = run_sequence(dll, cfg, _normal(n), ts_s=rs.ts_s, commands=_commands(n, heartbeat=(30, 30 + SYSTEM_LOST_TICKS - 1, 0.0)))
    assert set(np.asarray(short["charge_enable"]).tolist()) == {1} and set(short["fw_status"].tolist()) == {0.0}   # 1.9 s

    lost = run_sequence(dll, cfg, _normal(n), ts_s=rs.ts_s, commands=_commands(n, heartbeat=(30, 80, 0.0)))
    first = 30 + SYSTEM_LOST_TICKS - 1          # last heard in tick 29; 2.0 s later is tick 49
    for fet in ("charge_enable", "discharge_enable"):
        assert _levels(lost[fet], 1, 0, first, 80, n), fet                  # and on again in the tick it is heard
    assert _levels(lost["fw_status"], 0, FLAG_SYSTEM_LOST, first, 80, n)
    assert _levels(_report(lost, "fault_pin"), 0, 1, first, 80, n)
    assert _levels(_report(lost, "discharge_limit_a"), DISCHARGE_LIMIT_A, 0, first, 80, n)
    assert _report(lost, "alive_counter").tolist() == [float(k + 1) for k in range(n)]      # the host itself goes on


@needs_msvc
def test_a_shutdown_request_opens_both_fets_and_then_lets_the_supply_go(built, m50t):
    rs, cfg, _, _, _ = m50t
    n = 120
    dll = DutDll(built["example"].dll)
    bounce = run_sequence(dll, cfg, _normal(n), ts_s=rs.ts_s, commands=_commands(n, shutdown_request=(30, 30 + SHUTDOWN_POLLS - 1, 1.0)))
    assert set(np.asarray(bounce["charge_enable"]).tolist()) == {1} and set(bounce["fw_supply_hold"].tolist()) == {1.0}

    log = run_sequence(dll, cfg, _normal(n), ts_s=rs.ts_s, commands=_commands(n, shutdown_request=(30, n, 1.0)))
    decided = 30 + SHUTDOWN_POLLS - 1           # the third poll with the request: both FETs off through the gauge
    for fet in ("charge_enable", "discharge_enable"):
        assert _levels(log[fet], 1, 0, decided, n, n), fet
    assert _levels(log["fw_status"], 0, FLAG_SHUTDOWN_REQUEST, decided, n, n)                    # latched
    assert _levels(log["fw_supply_hold"], 1, 0, decided + 1, n, n)          # one poll later the gauge has confirmed
    power = _report(log, "power_mode")
    assert power.tolist() == [0.0] * decided + [2.0] * (n - decided)        # sent twice, then the board is off
    for name in ("charge_voltage_v", "charge_current_a", "charge_limit_a", "discharge_limit_a", "alive_counter", "fault_pin"):
        values = _report(log, name)
        assert not np.isnan(values[:decided + 2]).any() and np.isnan(values[decided + 2:]).all(), name   # nothing is sent any more
    assert _report(log, "charge_limit_a")[decided:decided + 2].tolist() == [0.0, 0.0]
    assert _report(log, "alive_counter")[decided + 1] == decided + 2
    assert set(np.asarray(log["status"]).tolist()) == {0} and set(np.asarray(log["fault_mask"]).tolist()) == {0}

    # the request can go again after the third poll: the shutdown is latched
    brief = run_sequence(dll, cfg, _normal(n), ts_s=rs.ts_s, commands=_commands(n, shutdown_request=(30, 30 + SHUTDOWN_POLLS, 1.0)))
    assert np.array_equal(brief["fw_supply_hold"], log["fw_supply_hold"]) and np.array_equal(brief["charge_enable"], log["charge_enable"])


@needs_msvc
def test_a_fault_of_the_gauge_shows_in_the_report(built, m50t):
    rs, cfg, _, _, _ = m50t
    n = 120
    dll = DutDll(built["example"].dll)
    hot = run_sequence(dll, cfg, np.tile(np.array([4.0, 3.9, 0.0, 60.0]), (n, 1)), ts_s=rs.ts_s)       # over-temperature at tick 49
    assert _levels(_report(hot, "fault_pin"), 0, 1, 49, n, n)
    assert _levels(_report(hot, "charge_limit_a"), CHARGE_LIMIT_A, 0, 49, n, n)
    assert _levels(_report(hot, "discharge_limit_a"), DISCHARGE_LIMIT_A, 0, 49, n, n)
    # over-voltage at tick 49. The lowest cell at 4.17 V reads 99 % in the table of the gauge: from 4.177 V on it reads
    # 100 %, and a full pack is asked no charge from its first tick, which would hide what the fault does to the request
    full = run_sequence(dll, cfg, np.tile(np.array([4.25, 4.17, 0.0, 25.0]), (n, 1)), ts_s=rs.ts_s)
    assert _levels(_report(full, "fault_pin"), 0, 1, 49, n, n) and _levels(_report(full, "charge_voltage_v"), CHARGER_V, 0, 49, n, n)
    assert _levels(_report(full, "charge_limit_a"), CHARGE_LIMIT_A, 0, 49, n, n)
    assert np.allclose(_report(full, "discharge_limit_a"), DISCHARGE_LIMIT_A)                         # discharging stays open
    silent = _normal(n)
    silent[30:40, 0] = np.nan                                                                         # 1 s without the gauge
    gone = run_sequence(dll, cfg, silent, ts_s=rs.ts_s)
    assert _report(gone, "fault_pin")[28:42].tolist() == [0.0, 0.0] + [1.0] * 10 + [1.0, 1.0]         # and the tick after it
    assert _report(gone, "charge_limit_a")[30:40].tolist() == [0.0] * 10


@needs_msvc
def test_the_missing_command_word_keeps_a_requested_shutdown_from_happening(built, m50t):
    """The defective copy sends the word that switches the FETs off without the word before it. The gauge ignores it,
    so the host never reads the confirmation it waits for: the FETs stay on and the board stays powered."""
    rs, cfg, _, _, _ = m50t
    n = 120
    log = run_sequence(DutDll(built["mfc_enable_missing"].dll), cfg, _normal(n), ts_s=rs.ts_s,
                       commands=_commands(n, shutdown_request=(30, n, 1.0)))
    assert set(np.asarray(log["charge_enable"]).tolist()) == {1} and set(np.asarray(log["discharge_enable"]).tolist()) == {1}
    assert set(log["fw_supply_hold"].tolist()) == {1.0}
    assert _levels(log["fw_status"], 0, FLAG_SHUTDOWN_REQUEST, 30 + SHUTDOWN_POLLS - 1, n, n)     # the host did decide
    assert _levels(_report(log, "power_mode"), 0, 2, 30 + SHUTDOWN_POLLS - 1, n, n)               # and says so


def test_the_scenario_of_the_shutdown_request_is_a_tier_a_scenario_with_commands(m50t):
    import jsonschema
    import yaml
    from bms_core.harness_a.dll_runner import commands_from_segments
    from bms_core.scenarios import ScenarioSpec, realise_tier_a
    schema = json.loads((ROOT / "contracts" / "scenario" / "1" / "scenario.schema.json").read_text(encoding="utf-8"))
    jsonschema.validators.validator_for(schema)(schema).validate(yaml.safe_load(SCENARIO_SHUTDOWN.read_text(encoding="utf-8")))
    spec = ScenarioSpec.load(SCENARIO_SHUTDOWN)
    assert (spec.id, spec.tier, spec.expect, spec.verifies) == (SCENARIO_SHUTDOWN.stem, "A", "no_trip", ["REQ-COV-TRIP-01"])
    assert realise_tier_a(spec, m50t[2]).shape == (120, 4)
    table = commands_from_segments(spec.segments)
    assert np.array_equal(table, _commands(120, shutdown_request=(30, 120, 1.0)), equal_nan=True)
    files = {q.name for q in (EXAMPLE / "scenarios").iterdir()}
    assert files == {SCENARIO.name, SCENARIO_SHUTDOWN.name, SCENARIO_CLOSED_LOOP.name}


@needs_msvc
def test_a_host_run_of_that_scenario_records_the_request_and_the_answer_and_does_not_judge_them(built, tmp_path):
    from bms_core.cli import main
    out = tmp_path / "runs"
    main(["run", str(SCENARIO_SHUTDOWN), "--reqset", str(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"),
          "--dut-params", str(ROOT / "dut" / "dut_params_v2.json"), "--dll", str(built["example"].dll), "--out", str(out)])
    (run,) = [q for q in out.iterdir() if q.is_dir()]
    rec = json.loads((run / "run_record.json").read_text(encoding="utf-8"))
    assert rec["artifacts"] == {"signals_csv": "signals.csv", "telemetry_csv": "telemetry.csv", "commands_csv": "commands.csv",
                                "report_csv": "report.csv"}
    checks = {c["check_id"]: c for c in rec["results"]["checks"]}
    assert rec["results"]["verdict"] == "INCONCLUSIVE"
    assert checks["CHK-TRACE-REFMODEL"]["verdict"] == "PASS"                    # the 30 ticks before the request
    answer = checks["CHK-COMMAND-RESPONSE"]
    assert (answer["verdict"], answer["reason_code"]) == ("INCONCLUSIVE", "REQ_UNDEFINED")
    assert answer["measured"] == {"first_command_tick": 30, "ticks_judged": 30, "ticks_recorded_only": 90,
                                  "commands": ["shutdown_request"]}
    with open(run / "commands.csv", encoding="utf-8", newline="") as fh:
        given = list(csv.DictReader(fh))
    with open(run / "report.csv", encoding="utf-8", newline="") as fh:
        sent = list(csv.DictReader(fh))
    assert [float(r["cmd_shutdown_request"]) for r in given] == [0.0] * 30 + [1.0] * 90
    assert [float(r["rpt_power_mode"]) for r in sent] == [0.0] * 32 + [2.0] * 88


# ----------------------------------------------------------------------------- what the host has (telemetry)
@needs_msvc
def test_the_telemetry_is_the_pack_value_in_the_units_of_the_gauge(built, m50t):
    rs, cfg, _, _, _ = m50t
    rng = np.random.default_rng(7)
    n = 400
    stim = np.column_stack([rng.uniform(3.2, 4.1, n), rng.uniform(2.9, 3.2, n), rng.uniform(-11.0, 11.0, n),
                            rng.uniform(-10.0, 45.0, n)])
    log = run_sequence(DutDll(built["example"].dll), cfg, stim, ts_s=rs.ts_s)
    assert set(np.asarray(log["status"]).tolist()) == {0}
    # a register holds the value rounded to its unit: 1 mV, 1 mA, 0.1 K (the inputs themselves are float32)
    assert np.max(np.abs(log["fw_max_group_voltage_v"] - log["max_group_voltage_v"])) <= 0.5e-3 + 1e-6
    assert np.max(np.abs(log["fw_min_group_voltage_v"] - log["min_group_voltage_v"])) <= 0.5e-3 + 1e-6
    assert np.max(np.abs(log["fw_pack_current_a"] - log["pack_current_a"])) <= 0.5e-3 + 1e-6
    assert np.max(np.abs(log["fw_temperature_c"] - log["temperature_c"])) <= 0.05 + 1e-4
    for col, unit in (("fw_max_group_voltage_v", 1e-3), ("fw_min_group_voltage_v", 1e-3), ("fw_pack_current_a", 1e-3)):
        counts = np.asarray(log[col], dtype=np.float64) / unit
        assert np.max(np.abs(counts - np.round(counts))) < 1e-2, col              # whole counts of the register
    assert np.all((log["fw_soc_pct"] >= 0) & (log["fw_soc_pct"] <= 100)) and np.all(log["fw_soc_pct"] == np.round(log["fw_soc_pct"]))
    assert set(np.asarray(log["fw_supply_hold"]).tolist()) == {1.0} and set(np.asarray(log["fw_status"]).tolist()) == {0.0}
    assert np.array_equal(log["fw_spare"], np.arange(1, n + 1))                  # the poll counter of the host


@needs_msvc
def test_the_telemetry_shows_the_range_of_the_current_register_and_a_tick_without_a_measurement(built, m50t):
    rs, cfg, _, _, _ = m50t
    stim = np.array([[4.0, 3.9, -38.5, 25.0]] * 2 + [[4.0, 3.9, 17.8, 25.0]] + [[np.nan, 3.9, 0.0, 25.0]] * 2 + [[4.0, 3.9, 1.5, 25.0]])
    log = run_sequence(DutDll(built["example"].dll), cfg, stim, ts_s=rs.ts_s)
    assert np.allclose(log["fw_pack_current_a"], [-32.768, -32.768, 17.8, 17.8, 17.8, 1.5], atol=1e-6)   # limit, then stale
    assert np.allclose(log["fw_temperature_c"], 25.05, atol=1e-4)                # 25.00 degC is 298.2 K in the register
    assert log["status"].tolist() == [0, 0, 0, -1, -1, 0]
    assert log["fw_status"].tolist()[3:5] == [1.0, 1.0]                          # HOST_FLAG_NO_GAUGE_DATA
    assert log["fw_spare"].tolist() == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]            # the host polls in every tick

    # the reset entry of the host runner puts the counter back: the next run starts at 1 again
    assert run_sequence(DutDll(built["example"].dll), cfg, stim[:2], ts_s=rs.ts_s)["fw_spare"].tolist() == [1.0, 2.0]


@needs_msvc
def test_asking_for_the_telemetry_changes_nothing(built, m50t):
    """The judged outputs are the same whether the platform asks for the telemetry after a tick or not."""
    rs, cfg, _, _, flat = m50t
    dll = DutDll(built["example"].dll)
    stim = _random_sequence(np.random.default_rng(5), flat, 1500)
    with_telemetry = run_sequence(dll, cfg, stim, ts_s=rs.ts_s)
    prepared, state, outputs = dll.prepare_config(cfg), dll.reset_state(), []
    for row in stim:
        r, state = dll.step(tuple(row), prepared, state)
        outputs.append((r.status, r.charge_enable, r.discharge_enable, r.fault_mask))
    for k, col in enumerate(("status", "charge_enable", "discharge_enable", "fault_mask")):
        assert np.asarray(with_telemetry[col]).tolist() == [o[k] for o in outputs], col


# ----------------------------------------------------------------------------- the C unit test
@needs_msvc
def test_the_c_unit_test_of_the_example_passes(built):
    info = build_and_run_unit_test(built["example"], UNIT_TEST, "unit_tests.exe")
    assert info["status"] == "passed", info
    assert re.search(r"gauge_host_smbus unit test: \d+ checks passed", info["output_tail"]), info["output_tail"]


@needs_msvc
@pytest.mark.parametrize("name", DEFECTS)
def test_the_c_unit_test_fails_on_a_defective_copy(built, name):
    info = build_and_run_unit_test(built[name], UNIT_TEST, "unit_tests.exe")
    assert info["status"] == "failed" and "FAIL: " in info["output_tail"], info


# ----------------------------------------------------------------------------- the defective copies
@pytest.mark.parametrize("name", DEFECTS)
def test_a_defective_copy_differs_from_the_example_only_in_the_driver_of_the_gauge(name):
    folder = FIXTURES / name
    for rel in SOURCES + HEADERS:
        same = (EXAMPLE / rel).read_bytes() == (folder / rel).read_bytes()
        assert same == (rel != "firmware/gauge_drv.c"), rel
    good = (EXAMPLE / "firmware" / "gauge_drv.c").read_text(encoding="utf-8").splitlines()
    bad = (folder / "firmware" / "gauge_drv.c").read_text(encoding="utf-8").splitlines()
    changed = sorted(set(good) ^ set(bad))
    assert 0 < len(changed) <= 10, changed
    assert any("DEFECT of this fixture" in line for line in changed)
    assert {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()} == set(SOURCES + HEADERS)


def _judged(dll: Path, m50t) -> dict:
    from bms_core.evidence import run_suite
    rs, cfg, _, specs, _ = m50t
    return {r.scenario_id: r for r in run_suite(specs, rs, cfg, dll).results}


@needs_msvc
def test_the_oracle_fails_the_missing_command_word_exactly_where_a_temperature_protection_trips(built, m50t):
    """The driver sends the word that switches the FETs off without the word that enables the manual FET control.
    The virtual gauge ignores it, as the IC would: a temperature fault then opens only the direction in use."""
    specs = {s.id: s for s in m50t[3]}
    good, bad = _judged(built["example"].dll, m50t), _judged(built["mfc_enable_missing"].dll, m50t)
    fails = {s for s, r in bad.items() if r.verdict == "FAIL"}
    assert len(fails) == 38
    for sid in fails:
        assert TEMPERATURE_REQS & set(specs[sid].verifies), sid
        assert "FET_MISMATCH" in bad[sid].reason_codes, (sid, bad[sid].reason_codes)
    for sid, r in bad.items():
        if sid not in fails:
            assert (r.verdict, list(r.reason_codes)) == (good[sid].verdict, list(good[sid].reason_codes)), sid
    # the gauge still trips in time and the host still reports the fault; only the other FET is wrong
    checks = {c["check_id"]: c["verdict"] for c in bad["SCN-OT-THR-AT-01"].checks}
    assert checks["CHK-TRIP-LATENCY"] == "PASS" and checks["CHK-FAULTMASK"] == "PASS"
    assert sorted(v for k, v in checks.items() if k.startswith("CHK-FET-")) == ["FAIL", "PASS"]


@needs_msvc
def test_the_oracle_fails_the_wrong_byte_order_wherever_a_protection_trips(built, m50t):
    """The driver puts the four bytes of a status block together in the wrong order, so the host reports other
    protections than the gauge has tripped."""
    good, bad = _judged(built["example"].dll, m50t), _judged(built["status_byte_order"].dll, m50t)
    fails = {s for s, r in bad.items() if r.verdict == "FAIL"}
    assert len(fails) == 113
    for sid in fails:
        assert "FAULTMASK_BIT_MISSING" in bad[sid].reason_codes, (sid, bad[sid].reason_codes)
    assert {s.split("-")[1] for s in fails} == {"COV", "CUV", "OCC", "OCD", "OT", "UT", "COMB"}
    for sid, r in bad.items():
        if sid not in fails:
            assert (r.verdict, list(r.reason_codes)) == (good[sid].verdict, list(good[sid].reason_codes)), sid


# ----------------------------------------------------------------------------- structure of the sources
STANDARD_HEADERS = {"stdint.h", "stddef.h", "float.h"}


def test_the_firmware_part_does_not_know_the_simulation():
    """The firmware under test reaches its board only through board.h, as it would on the MCU."""
    for rel in FIRMWARE_SOURCES + ("firmware/board.h", "firmware/gauge_drv.h", "firmware/host_app.h"):
        assert _includes(EXAMPLE / rel) <= STANDARD_HEADERS | {"board.h", "gauge_drv.h", "host_app.h"}, rel
        code = _code(EXAMPLE / rel)
        assert not re.search(r"\b(VGauge_|SimBoard_|VGAUGE_|bms_dut_)\w*", code), rel
    board = _code(EXAMPLE / "firmware" / "board.h")
    services = set(re.findall(r"\b(Board_\w+)\s*\(", board))
    assert services == {"Board_SmbusReadWord", "Board_SmbusWriteWord", "Board_SmbusReadBlock", "Board_Millis",
                        "Board_SetSupplyHold", "Board_ReadInputs", "Board_SendReport"}
    used = set()
    for rel in FIRMWARE_SOURCES:
        used |= set(re.findall(r"\b(Board_\w+)\s*\(", _code(EXAMPLE / rel)))
    assert used == services                                  # every service of the board is used by the firmware
    sim_board = _code(EXAMPLE / "sim" / "sim_board.c")
    for name in services:                                    # and provided by the simulation
        assert re.search(rf"^\w[\w \t\*]*\b{name}\s*\([^;{{]*\)\s*\{{", sim_board, flags=re.M), name


def test_the_virtual_gauge_does_not_know_the_firmware():
    """The model of the IC carries its own command codes and bit positions, so a wrong number in the driver of the
    firmware is not hidden by a shared header."""
    for rel in ("sim/virtual_gauge.c", "sim/virtual_gauge.h"):
        assert _includes(EXAMPLE / rel) <= STANDARD_HEADERS | {"virtual_gauge.h"}, rel
    assert _includes(EXAMPLE / "sim" / "sim_board.c") == {"sim_board.h", "stddef.h", "board.h", "virtual_gauge.h"}
    assert _includes(EXAMPLE / "sim" / "sim_board.h") == {"stdint.h", "board.h"}
    assert _includes(EXAMPLE / "sim" / "sim_command.c") == {"bms_dut_v2_command.h", "stddef.h", "board.h", "sim_board.h"}
    assert _includes(EXAMPLE / "sim" / "sim_report.c") == {"bms_dut_v2_report.h", "stddef.h", "stdint.h", "board.h",
                                                          "sim_board.h"}
    assert _includes(EXAMPLE / "sim" / "sim_entry.c") == {"bms_dut_v2.h", "bms_dut_v2_reset.h", "stddef.h", "host_app.h",
                                                         "sim_board.h", "virtual_gauge.h"}
    assert _includes(EXAMPLE / "sim" / "sim_telemetry.c") == {"bms_dut_v2_telemetry.h", "stddef.h", "stdint.h", "host_app.h",
                                                             "sim_board.h"}


def test_the_contract_entries_hold_no_protection_logic():
    """sim_entry.c wires: it compares no measured value and no threshold. Its only comparisons are the null checks,
    the loop bound and tests of flags."""
    code = _code(EXAMPLE / "sim" / "sim_entry.c")
    body = "\n".join(line for line in code.splitlines() if not line.lstrip().startswith("#"))
    assert not re.search(r"<=|>=", body)
    relational = [m.group(0) for m in re.finditer(r"[^-<>=!]\s*[<>]\s*[^<>=]", body.replace("->", "."))]
    assert all("BMS_DUT_V2_CHANNELS" in body[body.find(r) - 40: body.find(r) + 40] for r in relational), relational
    for name in ("thresholds", "delays"):
        uses = re.findall(rf"[^\n]*\b{name}\[[^\n]*", body)
        assert uses and all(re.search(rf"=\s*{name}\[", u) for u in uses if "const" not in u), uses
    for word in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c"):
        for line in body.splitlines():
            if word in line and "float" not in line:
                assert re.search(rf"=\s*{word}\s*;", line), line
    assert re.search(r"void\s+bms_dut_reset_v2\s*\(\s*void\s*\)\s*\{", body)


def test_the_command_and_report_entries_reach_only_the_board():
    """sim_command.c puts the values of the scenario onto the inputs of the simulated board, and sim_report.c hands
    out the report the host sent. Neither knows the gauge or the host application: what the firmware does with an
    input, and what it reports, is decided in firmware/ alone."""
    for rel in ("sim/sim_command.c", "sim/sim_report.c"):
        code = _code(EXAMPLE / rel)
        assert not re.search(r"\b(VGauge_|VGAUGE_|Host_|HOST_|GaugeDrv_|GAUGE_)\w*", code), rel
        assert set(re.findall(r"\b(SimBoard_\w+)\s*\(", code)) <= {"SimBoard_SetInputs", "SimBoard_LastReport",
                                                                    "SimBoard_ReportSentInThisPeriod", "SimBoard_SupplyHold"}, rel


def test_the_virtual_gauge_uses_the_limits_of_the_contract_and_the_numbers_of_the_driver():
    contract = (ROOT / "dut" / "interface" / "bms_dut_v2.h").read_text(encoding="utf-8")
    gauge_h = (EXAMPLE / "sim" / "virtual_gauge.h").read_text(encoding="utf-8")
    for ours, theirs in (("VGAUGE_TEMP_MIN_C", "BMS_DUT_V2_TEMP_MIN_C"), ("VGAUGE_TEMP_MAX_C", "BMS_DUT_V2_TEMP_MAX_C")):
        a = re.search(rf"#define\s+{ours}\s+\(([^)]+)\)", gauge_h)
        b = re.search(rf"#define\s+{theirs}\s+\(([^)]+)\)", contract)
        assert a and b and a.group(1) == b.group(1), (ours, theirs)

    def defines(path: Path) -> dict:
        return {m.group(1): m.group(2).replace(" ", "") for m in
                re.finditer(r"^[ \t]*#define[ \t]+(\w+)[ \t]+(\(1UL << \d+\)|0x[0-9A-Fa-f]+U)", _code(path), flags=re.M)}

    model, driver = defines(EXAMPLE / "sim" / "virtual_gauge.c"), defines(EXAMPLE / "firmware" / "gauge_drv.h")
    pairs = {"CMD_MANUFACTURER_ACCESS": "GAUGE_CMD_MANUFACTURER_ACCESS", "CMD_TEMPERATURE": "GAUGE_CMD_TEMPERATURE",
             "CMD_CURRENT": "GAUGE_CMD_CURRENT", "CMD_RELATIVE_SOC": "GAUGE_CMD_RELATIVE_SOC",
             "CMD_SAFETY_STATUS": "GAUGE_CMD_SAFETY_STATUS", "CMD_OPERATION_STATUS": "GAUGE_CMD_OPERATION_STATUS",
             "CMD_DA_STATUS_1": "GAUGE_CMD_DA_STATUS_1", "MAC_MFC_ENABLE": "GAUGE_MAC_MFC_ENABLE",
             "MAC_MFC_FETS_OFF": "GAUGE_MAC_MFC_FETS_OFF", "MAC_EMSHUT_EXIT": "GAUGE_MAC_EMSHUT_EXIT",
             "SAFETY_CUV": "GAUGE_SAFETY_CUV", "SAFETY_COV": "GAUGE_SAFETY_COV", "SAFETY_OCC1": "GAUGE_SAFETY_OCC1",
             "SAFETY_OCD1": "GAUGE_SAFETY_OCD1", "SAFETY_OTC": "GAUGE_SAFETY_OTC", "SAFETY_OTD": "GAUGE_SAFETY_OTD",
             "SAFETY_UTC": "GAUGE_SAFETY_UTC", "SAFETY_UTD": "GAUGE_SAFETY_UTD", "OP_DSG": "GAUGE_OP_DSG",
             "OP_CHG": "GAUGE_OP_CHG", "OP_EMSHUT": "GAUGE_OP_EMSHUT", "OP_SDV": "GAUGE_OP_SDV", "OP_XDSG": "GAUGE_OP_XDSG",
             "OP_XCHG": "GAUGE_OP_XCHG"}
    for ours, theirs in pairs.items():
        assert ours in model and theirs in driver and model[ours] == driver[theirs], (ours, theirs)
    assert defines(EXAMPLE / "sim" / "virtual_gauge.h")["VGAUGE_SMBUS_ADDRESS"] == driver["GAUGE_SMBUS_ADDRESS"]


def test_the_control_period_of_the_host_is_the_tick_of_the_requirement_set(m50t):
    rs = m50t[0]
    period = re.search(r"#define\s+HOST_POLL_PERIOD_MS\s+(\d+)U", (EXAMPLE / "firmware" / "host_app.h").read_text(encoding="utf-8"))
    assert period and int(period.group(1)) == round(rs.ts_s * 1000)


def test_the_data_flash_of_the_virtual_gauge_is_the_shipped_cell():
    """The open-circuit-voltage table and the design capacity of the virtual gauge describe the pack the platform
    ships (engine/plant). When that pack changes, these numbers of the gauge must follow, as its data flash would."""
    stage = json.loads((ROOT / "engine" / "plant" / "shipped_stage.json").read_text(encoding="utf-8"))["stage"]
    cell = json.loads((ROOT / "engine" / "plant" / f"m50t_{stage.lower()}.json").read_text(encoding="utf-8"))
    code = _code(EXAMPLE / "sim" / "virtual_gauge.c")

    def table(name: str) -> list[int]:
        m = re.search(rf"{name}\[OCV_POINTS\]\s*=\s*\{{([^}}]*)\}}", code)
        assert m, name
        return [int(x.strip().rstrip("U")) for x in m.group(1).split(",")]

    at_25_degc = cell["temp_bp_k"].index(298.15)
    assert table("OCV_SOC_PERMILLE") == [round(1000 * s) for s in cell["soc_bp"]]
    assert table("OCV_MV") == [round(1000 * row[at_25_degc]) for row in cell["ocv_v"]]
    capacity = re.search(r"#define\s+VGAUGE_DESIGN_CAPACITY_MAH\s+(\d+)L", (EXAMPLE / "sim" / "virtual_gauge.h").read_text(encoding="utf-8"))
    assert capacity and int(capacity.group(1)) == round(4 * cell["capacity_ah"] * 1000)          # 3S4P: four cells in parallel
