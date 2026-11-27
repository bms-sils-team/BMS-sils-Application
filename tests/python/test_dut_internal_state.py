"""Firmware with internal state (decision of the team lead, 2026-11-13).

The v2 contract hands all state to the DUT through the caller-owned arrays. Firmware that keeps state of its own, in
static or global variables, is still built and run, and its results say so:

* the builder reads the object files and lists every variable that lies in writable memory (file scope, external or
  static, and static variables inside a function; a const table is not listed) in the build record;
* firmware may define the optional reset entry ``void bms_dut_reset_v2(void)``. The builder then exports it, and
  the host runner calls it before every scenario, so a run does not depend on the runs before it;
* tests/fixtures/team_fw/static_state (with the reset entry) gets the verdicts of the copy without internal state;
  static_state_noreset gets FAILs that come from state left by an earlier scenario;
* the build, the command line and the UI show a note with the number and the names of the variables. The platform
  does not check MISRA C; the note only names the two advisory rules on the linkage and the scope of objects.

Builds need MSVC x64 (found with vswhere or BMS_VCVARS64); without it those tests are skipped, the others run.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core.dut_build import (MISRA_SCOPE_RULES, RESET_ENTRY, RESET_HEADER, build_dut,
                                closed_loop_note_where, internal_state_names, internal_state_note)
from bms_core.harness_a import DutConfig, DutDll, run_sequence
from bms_core.safety_vocab import find_forbidden

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "team_fw"
APP = ROOT / "app" / "streamlit_app.py"
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
ENTRY_ARGS = """float max_group_voltage_v, float min_group_voltage_v, float pack_current_a, float temperature_c,
                    const float thresholds[BMS_DUT_V2_THRESHOLDS], const uint32_t delays[BMS_DUT_V2_THRESHOLDS],
                    const uint32_t count_in[BMS_DUT_V2_CHANNELS], const int32_t tripped_in[BMS_DUT_V2_CHANNELS],
                    uint32_t count_out[BMS_DUT_V2_CHANNELS], int32_t tripped_out[BMS_DUT_V2_CHANNELS],
                    int32_t *charge_enable_out, int32_t *discharge_enable_out, uint32_t *fault_mask_out"""
# a DUT with one variable of every kind that keeps state, next to constants that do not
EVERY_KIND = """
#include "bms_dut_v2.h"
#include <stddef.h>

static const int TABLE[3] = {1, 2, 3};
static const char *const NAMES[2] = {"a", "b"};
static uint32_t s_tick;
static float s_last_voltage = 3.7f;
uint32_t g_run_count;
int g_mode = 2;

static int helper(int x)
{
    static int calls;
    calls += 1;
    return x + calls + TABLE[x % 3] + (NAMES[0][0] == 'a');
}

int bms_dut_step_v2(@ARGS@)
{
    uint32_t i;
    (void)min_group_voltage_v; (void)pack_current_a; (void)temperature_c; (void)thresholds; (void)delays;
    (void)count_in; (void)tripped_in;
    s_tick += 1U;
    g_run_count += (uint32_t)helper((int)(s_tick % 3U));
    s_last_voltage = max_group_voltage_v;
    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) { count_out[i] = 0U; tripped_out[i] = 0; }
    *charge_enable_out = (g_mode > 0) ? 1 : 0;
    *discharge_enable_out = (s_last_voltage > 0.0f) ? 1 : 0;
    *fault_mask_out = 0U;
    return 0;
}
""".replace("@ARGS@", ENTRY_ARGS)


def _team(variant: str, out: Path):
    return build_dut([FIX / variant / "Core" / "Src" / "team_bms_protect.c"], [FIX / variant / "Core" / "Inc"], out)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    root = tmp_path_factory.mktemp("internal_state")
    src = root / "every_kind_src" / "every_kind.c"
    src.parent.mkdir()
    src.write_text(EVERY_KIND, encoding="utf-8", newline="\n")
    out = {v: _team(v, root / v) for v in ("ok", "static_state", "static_state_noreset")}
    out["every_kind"] = build_dut([src], [], root / "every_kind")
    out["native"] = build_dut([ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"], [], root / "native")
    for name, r in out.items():
        assert r.ok, (name, r.reason)
    return out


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
    return rs, cfg, generate(reqs), cfg_dict


# ----------------------------------------------------------------------------- the note
STATE_2 = {"analysed": True, "reset_entry": None, "objects": [
    {"name": "s_count", "scope": "file", "function": None, "linkage": "internal", "section": ".bss", "source": "a.c"},
    {"name": "calls", "scope": "function", "function": "helper", "linkage": "internal", "section": ".bss", "source": "a.c"}]}


def test_no_note_without_internal_state():
    for state in (None, {}, {"analysed": True, "objects": [], "reset_entry": None},
                  {"analysed": True, "objects": [], "reset_entry": RESET_ENTRY}):
        for where in ("build", "host", "closed_loop", "closed_loop_reset"):
            assert internal_state_note(state, where=where) is None


def test_the_note_names_the_variables_the_reset_and_the_two_advisory_rules():
    with_reset = dict(STATE_2, reset_entry=RESET_ENTRY)
    texts = {(w, r): internal_state_note(with_reset if r else STATE_2, where=w)
             for w in ("build", "host", "closed_loop", "closed_loop_reset") for r in (False, True)}
    for (where, reset), text in texts.items():
        assert text.startswith("Note: this firmware keeps internal state in 2 static or global variables "
                               "(s_count, calls (in helper)). "), text
        assert text.endswith(f"The platform does not check MISRA C; a review of these variables against "
                             f"{MISRA_SCOPE_RULES} is recommended."), text
        assert find_forbidden(text) == [], text                     # no claim about a standard, only a recommendation
    assert "defines no reset entry (bms_dut_reset_v2), so a result can depend on the runs before it" in texts["host", False]
    assert texts["build", False] == texts["host", False]
    assert "defines the reset entry bms_dut_reset_v2, which the host runner calls before every scenario" in texts["build", True]
    assert "The platform called its reset entry bms_dut_reset_v2 before the run." in texts["host", True]
    # a closed-loop result says what the engine did: it called the reset entry when the simulation started, or not
    assert "The closed loop called its reset entry bms_dut_reset_v2 when the simulation started." in texts["closed_loop_reset", True]
    for key in (("closed_loop", False), ("closed_loop", True), ("closed_loop_reset", False)):
        assert ("The closed loop called no reset entry in this run, so the start state of the firmware was left to "
                "Simulink.") in texts[key], key
    assert closed_loop_note_where({"engine": {"dut": {"entry": "bms_dut_step_v2", "reset_entry": RESET_ENTRY}}}) == "closed_loop_reset"
    for record in (None, {}, {"engine": None}, {"engine": {"engine_status": "not_run"}}, {"engine": {"dut": {"entry": "bms_dut_step_v2"}}}):
        assert closed_loop_note_where(record) == "closed_loop", record
    one = dict(STATE_2, objects=STATE_2["objects"][:1])
    assert "in 1 static or global variable (s_count). " in internal_state_note(one)
    assert MISRA_SCOPE_RULES == "MISRA C:2012 Rules 8.7 and 8.9 (advisory)"
    with pytest.raises(ValueError):
        internal_state_note(STATE_2, where="report")


def test_long_lists_of_names_are_cut():
    many = {"objects": [{"name": f"v{k}", "function": None} for k in range(9)]}
    assert internal_state_names(many) == "v0, v1, v2, v3, v4, v5 and 3 more"
    assert internal_state_names(many, limit=20).count(",") == 8 and "more" not in internal_state_names(many, limit=20)


def test_the_reset_header_names_the_entry():
    assert RESET_ENTRY == "bms_dut_reset_v2" == db.OPTIONAL_ENTRIES["reset"]["symbol"]
    assert f"void {RESET_ENTRY}(void);" in RESET_HEADER.read_text(encoding="utf-8")


# ----------------------------------------------------------------------------- what the builder records
@needs_msvc
def test_the_builder_lists_every_kind_of_variable_that_keeps_state(built):
    state = built["every_kind"].record["internal_state"]
    assert state["analysed"] is True and state["reset_entry"] is None
    found = {(o["name"], o["scope"], o["function"], o["linkage"]) for o in state["objects"]}
    assert found == {("g_run_count", "file", None, "external"), ("g_mode", "file", None, "external"),
                     ("s_tick", "file", None, "internal"), ("s_last_voltage", "file", None, "internal"),
                     ("calls", "function", "helper", "internal")}
    assert {o["source"] for o in state["objects"]} == {"every_kind.c"}
    assert not {"TABLE", "NAMES"} & {o["name"] for o in state["objects"]}          # constants keep no state
    assert any("keeps internal state in 5 static or global variables" in n for n in built["every_kind"].record["notes"])


@needs_msvc
def test_firmware_without_internal_state_has_an_empty_list_and_the_same_dll_as_before(built):
    for name in ("ok", "native"):
        rec = built[name].record
        assert rec["internal_state"] == {"analysed": True, "objects": [], "reset_entry": None}, name
        assert rec["builder"]["version"] == db.BUILDER_VERSION
        assert tuple(int(x) for x in db.BUILDER_VERSION.split(".")) >= (1, 3, 0)     # the block exists since 1.3.0
        assert rec["dll"]["exports"] == ["bms_dut_step_v2"] and rec["def_file"]["path"].endswith("tools/bms_dut_v2.def")
        assert not [n for n in rec["notes"] if "internal state" in n]
    assert built["ok"].record["dll"]["sha256"] == built["native"].record["dll"]["sha256"]


@needs_msvc
def test_the_reset_entry_is_exported_only_when_the_firmware_defines_it(built):
    with_reset, without = built["static_state"].record, built["static_state_noreset"].record
    for rec in (with_reset, without):
        assert [(o["name"], o["scope"], o["linkage"]) for o in rec["internal_state"]["objects"]] == [
            ("s_count", "file", "internal"), ("s_tripped", "file", "internal")]
    assert with_reset["internal_state"]["reset_entry"] == RESET_ENTRY
    assert sorted(with_reset["dll"]["exports"]) == [RESET_ENTRY, "bms_dut_step_v2"]
    # the export file of a DUT with an optional entry is written for that build, next to the DLL (builder 1.5.0)
    export_file = Path(with_reset["def_file"]["path"])
    assert with_reset["def_file"]["generated"] is True and export_file.parent == Path(built["static_state"].dll).parent
    assert f"/DEF:{export_file}" in with_reset["link_flags"]
    listed = [ln.strip() for ln in export_file.read_text(encoding="ascii").splitlines()
              if ln.strip() and not ln.lstrip().startswith(";")]
    assert listed == ["LIBRARY bms_dut_v2", "EXPORTS", "bms_dut_step_v2", RESET_ENTRY]
    assert without["internal_state"]["reset_entry"] is None
    assert without["dll"]["exports"] == ["bms_dut_step_v2"]
    assert without["def_file"]["path"].endswith("tools/bms_dut_v2.def") and "generated" not in without["def_file"]
    assert db.verify_build_record(built["static_state"].dll)[0] is True


@needs_msvc
@pytest.mark.parametrize("definition, why", [
    ("int bms_dut_reset_v2(void)\n{\n    return 0;\n}\n", "the reset entry must be defined as 'void bms_dut_reset_v2(void)'"),
    ("void bms_dut_reset_v2(int hard)\n{\n    (void)hard;\n}\n", "the reset entry must be defined as 'void bms_dut_reset_v2(void)'"),
])
def test_a_reset_entry_in_another_form_is_an_interface_failure(tmp_path, definition, why):
    src = tmp_path / "src" / "team_bms_protect.c"
    src.parent.mkdir()
    good = (FIX / "static_state_noreset" / "Core" / "Src" / "team_bms_protect.c").read_text(encoding="utf-8")
    src.write_text(good + "\n" + definition, encoding="utf-8", newline="\n")
    r = build_dut([src], [FIX / "static_state_noreset" / "Core" / "Inc"], tmp_path / "out")
    assert r.status == "interface_failed" and why in r.reason, r.reason
    assert r.dll is None and not (tmp_path / "out" / "bms_dut_v2.dll").exists()


# ----------------------------------------------------------------------------- what the reset changes
def _cov_then_normal(cfg_dict: dict):
    cov_trip = cfg_dict["thresholds"][0]
    tripping = np.tile([cov_trip + 0.05, 3.60, 0.0, 25.0], (cfg_dict["delays"][0] + 5, 1))
    normal = np.tile([3.70, 3.60, 0.0, 25.0], (5, 1))
    return tripping, normal


@needs_msvc
def test_the_loader_calls_the_reset_entry_at_the_start_of_every_sequence(built, m50t):
    rs, cfg, _, cfg_dict = m50t
    tripping, normal = _cov_then_normal(cfg_dict)
    fresh = run_sequence(DutDll(built["ok"].dll), cfg, normal, ts_s=rs.ts_s)
    assert list(fresh["charge_enable"]) == [1] * 5

    with_reset = DutDll(built["static_state"].dll)
    assert with_reset.internal_state["reset_entry"] == RESET_ENTRY
    assert run_sequence(with_reset, cfg, tripping, ts_s=rs.ts_s)["charge_enable"][-1] == 0      # COV tripped at the end
    after = run_sequence(with_reset, cfg, normal, ts_s=rs.ts_s)
    for col in fresh:
        assert np.array_equal(np.asarray(after[col]), np.asarray(fresh[col]), equal_nan=True), col

    without = DutDll(built["static_state_noreset"].dll)
    assert without.internal_state["reset_entry"] is None
    assert run_sequence(without, cfg, tripping, ts_s=rs.ts_s)["charge_enable"][-1] == 0
    leaked = run_sequence(without, cfg, normal, ts_s=rs.ts_s)
    assert list(leaked["charge_enable"]) == [0] * 5            # still tripped: the state of the run before
    assert DutDll(built["ok"].dll).internal_state == {"analysed": True, "objects": [], "reset_entry": None}


@needs_msvc
def test_with_the_reset_entry_the_verdicts_equal_the_copy_without_internal_state(built, m50t):
    from bms_core.evidence import run_suite
    rs, cfg, specs, _ = m50t
    plain = run_suite(specs, rs, cfg, built["ok"].dll)
    stateful = run_suite(specs, rs, cfg, built["static_state"].dll)
    assert plain.counts == stateful.counts == {"PASS": 167, "INCONCLUSIVE": 7}
    assert [(r.scenario_id, r.verdict, list(r.reason_codes)) for r in stateful.results] == \
           [(r.scenario_id, r.verdict, list(r.reason_codes)) for r in plain.results]
    state = stateful.dut_check["build_record"]["internal_state"]
    assert "The platform called its reset entry" in internal_state_note(state, where="host")
    assert internal_state_note(plain.dut_check["build_record"]["internal_state"]) is None


@needs_msvc
def test_without_a_reset_entry_a_verdict_depends_on_the_scenarios_before_it(built, m50t):
    from bms_core.evidence import run_suite
    rs, cfg, specs, _ = m50t
    plain = {r.scenario_id: r.verdict for r in run_suite(specs, rs, cfg, built["ok"].dll).results}
    in_order = run_suite(specs, rs, cfg, built["static_state_noreset"].dll)
    differ = [r.scenario_id for r in in_order.results if r.verdict != plain[r.scenario_id]]
    assert differ and all(r.verdict == "FAIL" for r in in_order.results if r.scenario_id in differ), differ
    # the same scenarios alone, each as the first run of a fresh worker, are judged as for the copy without state
    for sid in differ[:2]:
        alone = run_suite([s for s in specs if s.id == sid], rs, cfg, built["static_state_noreset"].dll)
        assert alone.results[0].verdict == plain[sid], sid
    note = internal_state_note(in_order.dut_check["build_record"]["internal_state"], where="host")
    assert "so a result can depend on the runs before it" in note


# ----------------------------------------------------------------------------- where the note is shown
@needs_msvc
def test_the_command_line_prints_the_note_for_a_build_and_for_a_suite(built, tmp_path):
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8")
    src = FIX / "static_state_noreset" / "Core"
    b = subprocess.run([sys.executable, "-P", "-m", "bms_core.dut_build", "build", "--source", str(src / "Src" / "team_bms_protect.c"),
                        "--include", str(src / "Inc"), "--out", str(tmp_path / "b")],
                       cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert b.returncode == 0, b.stdout + b.stderr
    assert "Note: this firmware keeps internal state in 2 static or global variables (s_count, s_tripped)." in b.stdout
    scenario = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0" / "SCN-COV-THR-AT-01.yaml"
    for dll, expect in ((built["static_state"].dll, "The platform called its reset entry bms_dut_reset_v2 before the run."),
                        (built["static_state_noreset"].dll, "so a result can depend on the runs before it"),
                        (built["ok"].dll, None)):
        s = subprocess.run([sys.executable, "-P", "-m", "bms_core", "suite", str(scenario), "--reqset",
                            str(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"), "--dut-params",
                            str(ROOT / "dut" / "dut_params_v2.json"), "--dll", str(dll), "--out", str(tmp_path / "s.json")],
                           cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert s.returncode == 0, s.stdout + s.stderr
        assert ("keeps internal state" in s.stdout) == (expect is not None), s.stdout
        if expect:
            assert expect in s.stdout and MISRA_SCOPE_RULES in s.stdout


@needs_msvc
def test_the_app_shows_the_note_after_the_build_and_after_a_tier_a_run(tmp_path, monkeypatch):
    st_testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(tmp_path / "ui"))
    at = st_testing.AppTest.from_file(str(APP), default_timeout=300)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()

    def page(name):
        at.sidebar.radio[0].set_value(name).run()
        assert not at.exception, at.exception

    def click(prefix):
        next(b for b in at.button if b.label.startswith(prefix)).click().run()
        assert not at.exception, at.exception

    def warnings() -> str:
        return "\n".join(str(w.value) for w in at.warning)

    page("② Firmware (DUT)")
    at.radio(key="dut_radio").set_value("team firmware (your C sources and headers)").run()
    at.text_input(key="fw_folder").set_value(str(FIX / "static_state_noreset")).run()
    click("Copy the .c and .h files of this folder")
    click("Build for Tier A (MSVC)")
    assert "Build ok" in "\n".join(str(s.value) for s in at.success)
    assert "Note: this firmware keeps internal state in 2 static or global variables (s_count, s_tripped)." in warnings()
    assert "It defines no reset entry (bms_dut_reset_v2)" in warnings()

    page("④ Scenarios")
    at.multiselect[0].set_value(["THR", "TIM"]).run()
    click("Generate")
    page("⑤ Run")
    click("Run Tier A selection")
    assert "so a result can depend on the runs before it" in warnings()
    assert MISRA_SCOPE_RULES in warnings()
