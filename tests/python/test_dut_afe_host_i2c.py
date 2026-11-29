"""The AFE IC + host MCU example with a simulated I2C bus (dut/examples/afe_host_i2c).

The example has two parts. ``firmware/`` is the host MCU firmware, the code under test: a driver for the TI BQ76952
battery monitor, the host application that makes every protection decision, and the state of charge derived from
foxBMS 2. ``sim/`` stands for the board on the PC: a register model of the BQ76952, the simulated I2C bus and the
entries of the platform contract (bms_dut_step_v2, the reset entry, the telemetry entry). Requested on 2026-11-20.

Expectations:
* the descriptor names every source of the folder, and the example builds under the platform rules with its reset
  and telemetry entries; the build record lists the host's static state;
* on the 174 generated M50T scenarios it gets the verdict of the native v2 example everywhere except where the
  host's registers (1 mV, 10 mA, 0.1 K) cannot separate the deciding value from a threshold: on the voltage and
  current channels the five variants that need a value one float32 step from a whole-unit threshold
  (THR-JUSTBELOW, REC-JUSTBEYOND, TIM-INTERRUPT, REC-INTERRUPT, INT-DUTY), and on the temperature channels the six
  scenarios with a value exactly on a threshold that lies half-way between two units of 0.1 K (55, 50, -20 and
  -15 degC are 3281.5, 3231.5, 2531.5 and 2581.5);
* the state of charge starts from the open-circuit voltage table, counts the current in single precision as foxBMS 2
  does, and is set again from the open-circuit voltage once the pack has rested below 200 mA for 600 s;
* a measurement the monitor cannot deliver gives the fail-safe outputs of the contract, both FETs off (held by the
  pins), and every protection recovers from there by its own recovery count;
* a C unit test (tests/unit/test_afe_host_i2c.c) checks the register model against the BQ76952 manual (TI SLUUBY2B):
  units, FET Status and FET_CONTROL bits, checksum and length, refused writes, and the start-up configuration;
* the firmware part does not know the simulation, the contract entries hold no protection logic, and the state of
  charge keeps the licence notice of foxBMS 2 (also in the README, for a binary).
Builds need MSVC x64 (found with vswhere or BMS_VCVARS64); without it those tests are skipped, the others run.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core.dut_build import build_and_run_unit_test, build_dut
from bms_core.harness_a import DutConfig, DutDll
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2, TickStepper

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "dut" / "examples" / "afe_host_i2c"
DESCRIPTOR = ROOT / "dut" / "dut_afe_host_i2c_example.json"
UNIT_TEST = ROOT / "tests" / "unit" / "test_afe_host_i2c.c"
FIRMWARE_SOURCES = ("firmware/bq76952.c", "firmware/host_app.c", "firmware/soc_counting.c")
SIM_SOURCES = ("sim/sim_board.c", "sim/sim_entry.c", "sim/sim_telemetry.c", "sim/virtual_afe.c")
RESOLUTION_VARIANTS = {"THR-JUSTBELOW", "REC-JUSTBEYOND", "TIM-INTERRUPT", "REC-INTERRUPT", "INT-DUTY"}
WHOLE_UNIT_CHANNELS = ("COV", "CUV", "OCC", "OCD")
HALF_WAY_SCENARIOS = {"SCN-OT-REC-AT-01", "SCN-OT-REC-INTERRUPT-01", "SCN-OT-SENS-QUANT-01", "SCN-UT-THR-AT-01",
                      "SCN-UT-TIM-INTERRUPT-01", "SCN-UT-SENS-QUANT-01"}
FAIL_SAFE_MASK = 0x8000003F

HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    d = json.loads(DESCRIPTOR.read_text(encoding="utf-8"))
    r = build_dut([ROOT / s for s in d["sources"]], [ROOT / i for i in d["include_dirs"]],
                  tmp_path_factory.mktemp("afe_host_i2c"))
    assert r.ok, r.reason
    return r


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
    return rs, cfg, specs


def _code(rel: str) -> str:
    return db.strip_c_comments((EXAMPLE / rel).read_text(encoding="utf-8"))


def _variant(scenario_id: str) -> str:
    return "-".join(scenario_id.split("-")[2:-1])


# ---------------------------------------------------------------- the folder and the build

def test_descriptor_names_every_source_of_the_folder():
    d = json.loads(DESCRIPTOR.read_text(encoding="utf-8"))
    on_disk = sorted(p.relative_to(ROOT).as_posix() for p in EXAMPLE.rglob("*.c"))
    assert sorted(d["sources"]) == on_disk
    assert sorted(Path(s).relative_to("dut/examples/afe_host_i2c").as_posix() for s in d["sources"]) == \
        sorted(FIRMWARE_SOURCES + SIM_SOURCES)
    assert d["entry"] == "bms_dut_step_v2"
    assert d["include_dirs"] == ["dut/examples/afe_host_i2c/firmware", "dut/examples/afe_host_i2c/sim", "dut/interface"]


@needs_msvc
def test_builds_under_the_platform_rules(built):
    record = json.loads((built.dll.parent / "build_record.json").read_text(encoding="utf-8"))
    assert record["status"] == "ok"
    assert record["telemetry"]["entry"] == "bms_dut_telemetry_v2"
    assert record["report"] is None
    state = record["internal_state"]
    assert state["analysed"] is True and state["reset_entry"] == "bms_dut_reset_v2"
    where = {o["name"]: o["source"] for o in state["objects"]}
    assert where == {"s_status": "host_app.c", "s_settings": "host_app.c", "s_settings_valid": "host_app.c",
                     "s_trip_units": "host_app.c", "s_recovery_units": "host_app.c", "s_configured": "host_app.c",
                     "s_pins_held": "host_app.c", "s_fet_control_known": "host_app.c", "s_last_poll_ms": "host_app.c",
                     "s_polled_before": "host_app.c", "s_millis": "sim_board.c", "s_powered": "sim_entry.c",
                     "s": "virtual_afe.c"}


# ---------------------------------------------------------------- Tier A against the native example

@needs_msvc
def test_tier_a_differs_from_the_native_example_only_below_the_register_resolution(built, reference_dll, m50t):
    from bms_core.evidence.suite import run_suite
    rs, cfg, specs = m50t
    afe = {r.scenario_id: r.verdict for r in run_suite(specs, rs, cfg, built.dll).results}
    ref = {r.scenario_id: r.verdict for r in run_suite(specs, rs, cfg, reference_dll).results}
    assert Counter(ref.values()) == {"PASS": 167, "INCONCLUSIVE": 7}
    assert Counter(afe.values()) == {"PASS": 141, "FAIL": 26, "INCONCLUSIVE": 7}
    differ = {k for k in ref if ref[k] != afe[k]}
    assert {(ref[k], afe[k]) for k in differ} == {("PASS", "FAIL")}
    assert differ == {f"SCN-{ch}-{v}-01" for ch in WHOLE_UNIT_CHANNELS for v in RESOLUTION_VARIANTS} | HALF_WAY_SCENARIOS


def test_the_differences_are_values_the_registers_cannot_separate_from_a_threshold():
    """A whole-unit variant puts a value one float32 step from a threshold on the side that must not count; a
    half-way scenario puts a temperature exactly on a threshold of 55, 50, -20 or -15 degC (exactly, or by a
    quantised sensor)."""
    scen = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0"
    for v in RESOLUTION_VARIANTS:
        text = (scen / f"SCN-COV-{v}-01.yaml").read_text(encoding="utf-8")
        assert re.search(r":\s*(thr-1ulp|rec\+1ulp)\s*$", text, flags=re.M), v
    for sid in HALF_WAY_SCENARIOS:
        text = (scen / f"{sid}.yaml").read_text(encoding="utf-8")
        assert re.search(r"temperature_c:\s*(thr|rec)\s*$", text, flags=re.M) or "type: quantize" in text, sid
    for celsius in (55.0, 50.0, -20.0, -15.0):
        assert (celsius * 10.0 + 2731.5) % 1.0 == 0.5


# ---------------------------------------------------------------- the state of charge

@needs_msvc
def test_state_of_charge_counts_and_recalibrates_like_foxbms(built, m50t):
    _, cfg, _ = m50t
    st = TickStepper(DutDll(built.dll, entry="step", interface="v2"), cfg)
    for _ in range(100):                               # 10 s at rest: the start value from the table
        st.step(3.722, 3.700, 0.0, 25.0)
    t = st.telemetry_values()
    lowest_start = t[4]
    assert lowest_start == pytest.approx(45.0 + 5.0 * 30.0 / 39.0, abs=1e-4)      # 3700 mV between 3670 and 3709
    assert t[7] == pytest.approx(50.0 + 5.0 * (3711 - 3709) / 48.0, abs=1e-4)      # average cell (3722+3700+3711)/3, between 3709 and 3757
    assert (int(t[5]) >> 8) & 3 == 2                   # still relaxing: the timer starts full at power-on
    for _ in range(10000):                             # 1000 s at -10 A
        st.step(3.722, 3.700, -10.0, 25.0)
    t = st.telemetry_values()
    f = np.float32
    delta = ((f(-1000.0) * f(10.0) * f(0.1)) / (f(19400.0) * f(3600.0))) * f(100.0)
    s = f(lowest_start)
    for _ in range(10000):
        s = f(s + delta)
    assert t[4] == pytest.approx(float(s), abs=2e-4)   # single precision, as foxBMS 2 computes
    assert lowest_start - t[4] == pytest.approx(10.0 * 1000.0 / (19.4 * 3600.0) * 100.0, abs=0.02)
    assert (int(t[5]) >> 8) & 3 == 1                   # discharging
    for k in range(6001):                              # rest: 600 s of relaxation, then at rest
        st.step(3.722, 3.700, 0.0, 25.0)
        if k == 5999:
            assert (int(st.telemetry_values()[5]) >> 8) & 3 == 2
            assert st.telemetry_values()[4] == pytest.approx(t[4], abs=1e-6)
    t = st.telemetry_values()
    assert (int(t[5]) >> 8) & 3 == 3
    assert t[4] == pytest.approx(lowest_start, abs=1e-4)   # set again from the open-circuit voltage


def test_the_table_of_the_state_of_charge_is_the_shipped_cell():
    """The open-circuit-voltage table of firmware/soc_counting.c is that of the cell model the platform ships
    (engine/plant) at 25 degC, rounded to 1 mV, like the table of the virtual gauge of the gauge example
    (test_the_data_flash_of_the_virtual_gauge_is_the_shipped_cell in tests/python/test_dut_gauge_host_smbus.py). When
    the shipped cell changes, this table must follow. The capacity the firmware counts with is not pinned here: it is
    4 x 4850 mAh of the cell's specification and not the capacity of the model (README, "The state of charge")."""
    stage = json.loads((ROOT / "engine" / "plant" / "shipped_stage.json").read_text(encoding="utf-8"))["stage"]
    cell = json.loads((ROOT / "engine" / "plant" / f"m50t_{stage.lower()}.json").read_text(encoding="utf-8"))
    code = _code("firmware/soc_counting.c")

    def table(name: str) -> list[str]:
        m = re.search(rf"{name}\[SOC_TABLE_POINTS\]\s*=\s*\{{([^}}]*)\}}", code)
        assert m, name
        return [x.strip() for x in m.group(1).split(",")]

    at_25_degc = cell["temp_bp_k"].index(298.15)
    assert [float(x.rstrip("f")) for x in table("TABLE_SOC_PERC")] == pytest.approx([100.0 * s for s in cell["soc_bp"]], abs=1e-9)
    assert [int(x) for x in table("TABLE_MV")] == [round(1000 * row[at_25_degc]) for row in cell["ocv_v"]]


# ---------------------------------------------------------------- a failed measurement

@needs_msvc
def test_a_failed_measurement_gives_the_fail_safe_and_every_protection_recovers(built, m50t):
    _, cfg, _ = m50t
    st = TickStepper(DutDll(built.dll, entry="step", interface="v2"), cfg)
    assert st.step(3.80, 3.70, 0.0, 25.0) == 0
    assert (st.charge_enable, st.discharge_enable, st.fault_mask) == (1, 1, 0)
    assert st.step(float("nan"), 3.70, 0.0, 25.0) == -1
    assert (st.charge_enable, st.discharge_enable, st.fault_mask) == (0, 0, FAIL_SAFE_MASK)
    ticks_off = 0
    while True:                                        # valid again: every protection must count its recovery
        assert st.step(3.80, 3.70, 0.0, 25.0) == 0
        if st.fault_mask == 0:
            break
        ticks_off += 1
        assert ticks_off < 100
    assert (st.charge_enable, st.discharge_enable) == (1, 1)
    assert ticks_off + 1 == max(cfg.as_flat()[1][1::2])   # the longest recovery delay (OT, UT: 50 ticks)


# ---------------------------------------------------------------- the C unit test

@needs_msvc
def test_the_c_unit_test_of_the_example_passes(built):
    info = build_and_run_unit_test(built, UNIT_TEST, "unit_tests.exe")
    assert info["status"] == "passed", info
    assert re.search(r"afe_host_i2c unit test: \d+ checks passed", info["output_tail"]), info["output_tail"]


# ---------------------------------------------------------------- the build script

@needs_msvc
def test_the_build_script_builds_both_host_examples_from_their_descriptors(tmp_path):
    """tools/build_dut_dll.ps1 has the two host examples as targets (requested on 2026-11-21: page 2 offers them, and its
    build button runs the script). Their sources come from the descriptors, and the builder exports the optional
    entries of each."""
    import subprocess
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(ROOT / "tools" / "build_dut_dll.ps1"), "-Targets", "afe_host_i2c,gauge_host_smbus",
                        "-OutRoot", str(tmp_path)], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    for out, descriptor, report in (("dut_afe_host_i2c", DESCRIPTOR, None),
                                    ("dut_gauge_host_smbus", ROOT / "dut" / "dut_gauge_host_smbus_example.json",
                                     "bms_dut_report_v2")):
        record = json.loads((tmp_path / out / "build_record.json").read_text(encoding="utf-8"))
        assert record["status"] == "ok", out
        d = json.loads(descriptor.read_text(encoding="utf-8"))
        assert sorted(Path(s["path"]).as_posix().rsplit("/dut/", 1)[1] for s in record["sources"]) == \
            sorted(s.split("dut/", 1)[1] for s in d["sources"]), out
        assert record["internal_state"]["reset_entry"] == "bms_dut_reset_v2", out
        assert record["telemetry"]["entry"] == "bms_dut_telemetry_v2", out
        assert (record["report"] or {}).get("entry") == report, out


# ---------------------------------------------------------------- separation and notices

def test_firmware_does_not_know_the_simulation():
    for rel in FIRMWARE_SOURCES + ("firmware/board.h", "firmware/bq76952.h", "firmware/host_app.h",
                                   "firmware/soc_counting.h"):
        code = _code(rel)
        assert "virtual_afe" not in code and "sim_board" not in code and "VAfe_" not in code, rel


def test_the_contract_entries_hold_no_protection_logic():
    code = _code("sim/sim_entry.c")
    assert not re.search(r"(>=|<=)\s*(thresholds|settings)", code)
    assert not re.search(r"\b(max|min)_group_voltage_v\s*(>|<)", code)


def test_the_state_of_charge_keeps_the_foxbms_notice():
    soc = (EXAMPLE / "firmware" / "soc_counting.c").read_text(encoding="utf-8")
    readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
    for line in ("Fraunhofer-Gesellschaft zur Foerderung der angewandten Forschung e.V.",
                 "SPDX-License-Identifier: BSD-3-Clause",
                 "Redistributions of source code must retain the above copyright notice",
                 "Neither the name of the copyright holder nor the names of its",
                 "OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE."):
        assert line in soc and line in readme, line
    assert "This product includes parts of foxBMS" in soc and "This product includes parts of foxBMS" in readme
