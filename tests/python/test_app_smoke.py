"""Streamlit UI smoke test (no MATLAB, no DLL build): every page renders without exceptions
and the requirements page offers the recommended DUT configuration. Also: the DUT configuration
follows the pack (gap G8) and the run plot's derived group-SOC panel (gap G9), on page ⑥ and in
the report; and the review findings of 2026-11-08 on the run, results and report pages (Tier A
result message, the pack of queued closed-loop runs, MATLAB missing, a DLL without a build record,
the basis caption, the suites of a report)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from test_app_live import _details  # noqa: E402  page ⑥ folds under its verdict summary

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

APP = Path(__file__).resolve().parents[2] / "app" / "streamlit_app.py"
PAGES = ["① Pack & cell", "② Firmware (DUT)", "③ Requirements & thresholds", "④ Scenarios", "⑤ Run", "⑥ Results", "⑦ Report"]


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders(page):
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, f"{page}: {at.exception}"


def test_requirements_page_shows_recommended_dut_config():
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    at.sidebar.radio[0].set_value("③ Requirements & thresholds").run()
    assert not at.exception
    assert at.session_state["dut_params"] is not None
    thr = at.session_state["dut_params"]["thresholds"]
    assert thr[:2] == [4.2, 4.1] and thr[8:] == [55.0, 50.0, -20.0, -15.0]


def _selectbox(at, label: str):
    return next(s for s in at.selectbox if s.label == label)


def test_pack_page_shows_and_sets_the_initial_hysteresis_state_on_s6():
    """Reviewer finding (2026-11-03): S6 could be picked, but every closed-loop job then started all cells at the plant
    file's h0 = +1 without the page saying so. The pack page now states the state and lets it be chosen; a stage without
    hysteresis offers no such choice and writes no such field."""
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    assert not at.exception
    _selectbox(at, "Cell parameter stage").set_value("S6").run()
    assert not at.exception
    caps = " ".join(c.value for c in at.caption)
    assert "Stage S6 has the one-state OCV hysteresis (oneStateModel" in caps and "start every cell at h0 = +1" in caps
    hyst = _selectbox(at, "Initial hysteresis state of every cell")
    hyst.set_value("-1: discharge branch").run()
    assert not at.exception
    assert at.session_state["pack"]["initial_hysteresis_state"] == -1.0
    assert "start every cell at h0 = -1" in " ".join(c.value for c in at.caption)
    _selectbox(at, "Cell parameter stage").set_value("S5").run()
    assert not at.exception
    assert not [s for s in at.selectbox if s.label == "Initial hysteresis state of every cell"]
    assert at.session_state["pack"]["initial_hysteresis_state"] is None


def test_scenarios_page_generates_selection():
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    at.sidebar.radio[0].set_value("④ Scenarios").run()
    assert not at.exception
    buttons = [b for b in at.button if "Generate" in b.label]
    assert buttons
    buttons[0].click().run()
    assert not at.exception
    assert len(at.session_state["selected_specs"]) > 0


# ----------------------------------------------------------------------------- G8: the DUT configuration follows the pack
ROOT = Path(__file__).resolve().parents[2]


def _number_input(at, label: str):
    return next(n for n in at.number_input if n.label == label)


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _page(at, page: str):
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, f"{page}: {at.exception}"
    return at


@pytest.fixture
def ui_dir(tmp_path, monkeypatch):
    """The app writes its own outputs (UI suites, saved DUT configuration, firmware copies) under BMS_SILS_UI_DIR."""
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


def test_dut_config_follows_np_and_temperature(ui_dir):
    """Capability check K1 (B2_np4_then_np3): after deriving at Np 4 and switching to Np 3 the UI kept the Np 4
    thresholds (derived_from.np 4, OCD -26.19 A) under the caption 'DUT config recommended'. Now a change of Np or of the
    temperature re-derives the configuration, or clears it and says why."""
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    assert not at.exception
    p = at.session_state["dut_params"]
    assert p["derived_from"]["np"] == 4 and p["thresholds"][6] == -26.19

    _number_input(at, "Np (parallel cells)").set_value(3).run()
    assert not at.exception
    assert at.session_state["pack"]["np"] == 3
    assert at.session_state["dut_params"] is None
    note = at.session_state["dut_params_note"]
    assert "Np 3 at 25 °C" in note and "was for Np 4 at 25 °C" in note and "cleared" in note, note

    _number_input(at, "Cell temperature [°C]").set_value(20.0).run()
    _number_input(at, "Np (parallel cells)").set_value(4).run()
    assert not at.exception
    p = at.session_state["dut_params"]
    assert p is not None and p["derived_from"]["np"] == 4 and p["derived_from"]["temperature_c"] == 20.0
    # 20 °C selects the 0-25 °C rows of the over-current requirements: other thresholds than at 25 °C
    assert p["derived_from"]["requirements"]["OCC"] == "REQ-OCC-TRIP-02" and p["thresholds"][4] == 5.24
    assert p["derived_from"]["requirements"]["OCD"] == "REQ-OCD-TRIP-02" and p["thresholds"][6] == -52.38


def test_edited_dut_config_is_replaced_when_np_changes(ui_dir):
    """Edited thresholds belong to the conditions they were edited for: kept while the pack stays, re-derived (with a
    note naming the edit) when Np changes; the run page caption says which one is in use."""
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    p = dict(at.session_state["dut_params"])
    p["thresholds"] = list(p["thresholds"])
    p["thresholds"][0] = 4.19
    p["edited_in_ui"] = "2026-11-06T10:00:00"
    at.session_state["dut_params"] = p
    _page(at, "⑤ Run")
    assert at.session_state["dut_params"]["thresholds"][0] == 4.19
    assert "DUT config: edited in UI (2026-11-06T10:00:00), for Np 4 at 25 °C" in _texts(at.caption)
    _page(at, "① Pack & cell")
    _number_input(at, "Np (parallel cells)").set_value(3).run()
    assert "(edited in the UI) was for Np 4 at 25 °C" in at.session_state["dut_params_note"]
    _number_input(at, "Np (parallel cells)").set_value(4).run()
    assert not at.exception
    p = at.session_state["dut_params"]
    assert p["thresholds"][0] == 4.2 and "edited_in_ui" not in p
    _page(at, "⑤ Run")
    assert "DUT config: recommended for Np 4 at 25 °C" in _texts(at.caption)


def test_run_is_blocked_with_a_clear_message_when_no_over_current_requirement_applies(ui_dir):
    """K1 (B1_np3_first): at Np 3 the run page said 'DUT config edited in UI' although there was none, and only a
    disabled button told that nothing could run. Now the page says why runs are blocked, per channel, from the
    requirement set's applicability."""
    from bms_core.scenarios import ScenarioSpec

    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.session_state["selected_specs"] = [ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml")]
    at.run()
    _number_input(at, "Np (parallel cells)").set_value(3).run()
    _page(at, "⑤ Run")
    errors = _texts(at.error)
    assert "Runs are blocked" in errors
    assert "no OCC trip requirement applies at Np 3, 25 °C" in errors and "no OCD trip requirement applies at Np 3, 25 °C" in errors
    assert "REQ-OCD-TRIP-01 (Np 4..4 at 25..55 °C)" in errors          # what the requirement set does cover
    caps = _texts(at.caption)
    assert "DUT config: none for this pack" in caps and "edited in UI" not in caps
    queue = next(b for b in at.button if b.label == "Start")
    assert queue.disabled


def test_sidebar_shows_the_pack_of_this_run(ui_dir):
    """K1: the sidebar showed the previous topology until the next rerun ('16S4P' right after setting Np 8 on 16S)."""
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _number_input(at, "Ns (series groups)").set_value(16).run()
    assert "**Pack:** 16S4P @ 25 °C" in _texts(at.sidebar.markdown)
    _number_input(at, "Np (parallel cells)").set_value(8).run()
    side = _texts(at.sidebar.markdown)
    assert "**Pack:** 16S8P @ 25 °C" in side and "DUT config: none for this pack" in side
    _number_input(at, "Np (parallel cells)").set_value(4).run()
    assert "**DUT config: recommended for Np 4 at 25 °C**" in _texts(at.sidebar.markdown)


# ----------------------------------------------------------------------------- G9: derived group SOC in the run plot
EVIDENCE_K1 = ROOT / "evidence" / "2026-11-06" / "capability_check" / "_capcheck_k1"
SOC_LABEL = "derived (equal current sharing), not logged by the plant"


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
                          "lines": [(ln.get_label(), [float(x) for x in ln.get_xdata()], [float(y) for y in ln.get_ydata()])
                                    for ln in a.get_lines()]} for a in fig.axes])
        return real_close(fig)

    monkeypatch.setattr(plt, "close", _close)
    return seen


def _write_run(d: Path, *, np_cells: int = 2, initial_soc=((0.6, 0.6), (0.5, 0.5)), current_a: float = -10.0,
               duration_s: int = 360, capacity_ah: float = 5.0, plant: bool = True, tier: str = "B") -> Path:
    """A minimal run folder: signals.csv every second, and for a closed-loop run plant.csv, job.json and result.json."""
    import json

    d.mkdir(parents=True)
    ns = len(initial_soc)
    chans = ("cov", "cuv", "occ", "ocd", "ot", "ut")
    with open(d / "signals.csv", "w", encoding="utf-8", newline="") as fh:
        fh.write("t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,status,"
                 + ",".join(f"trip_{c}" for c in chans) + ",charge_enable,discharge_enable,fault_mask\n")
        for k in range(duration_s + 1):
            fh.write(f"{k},3.7,3.6,{current_a},25,0," + ",".join("0" for _ in chans) + ",1,1,0\n")
    pack = {"ns": ns, "np": np_cells, "cell_stage": "S5", "initial_soc": [list(r) for r in initial_soc], "temperature_c": 25.0,
            "deviation": {"capacity_pct": 0, "r0_pct": 0, "ocv_pct": 0, "rc_pct": 0, "tau_pct": 0}}
    if plant:
        with open(d / "plant.csv", "w", encoding="utf-8", newline="") as fh:
            fh.write("t," + ",".join(f"v_group_{g + 1}" for g in range(ns)) + ",i_pack_a,i_cmd_a\n")
            for k in range(duration_s + 1):
                fh.write(f"{k}," + ",".join("3.65" for _ in range(ns)) + f",{current_a},{current_a}\n")
        (d / "job.json").write_text(json.dumps({"id": "JOB-SCN-TEST", "pack": pack}), encoding="utf-8")
        (d / "result.json").write_text(json.dumps({"engine_status": "ok", "cell_stage": "S5", "cell_capacity_ah": capacity_ah}),
                                       encoding="utf-8")
    rec = {"run_id": d.name, "tier": tier, "created_utc": "2026-11-06T00:00:00+00:00",
           "scenario": {"id": "SCN-SOC-PANEL", "verifies": [], "expect": "no_trip", "faults": [], "pack": pack},
           "harness": {"ts_s": 1.0}, "engine": {"engine_status": "ok", "cell_capacity_ah": capacity_ah},
           "results": {"verdict": "PASS", "basis": ["assumed"], "checks": []}}
    (d / "run_record.json").write_text(json.dumps(rec), encoding="utf-8")
    return d


def _soc_axes(fig: list[dict]) -> dict:
    found = [a for a in fig if SOC_LABEL in a["title"]]
    assert len(found) == 1, [a["title"] for a in fig]
    return found[0]


def test_plot_run_draws_the_group_soc_derived_with_the_gate_rule(tmp_path, figures):
    """G9: a closed-loop run plot gets a group-SOC panel, Coulomb-counted from the logged pack current with the equal
    sharing among the Np cells and the stage capacity, labelled as derived. -10 A for 360 s on 2 cells of 5 Ah moves
    every cell by -10 * 360 / (5 * 2 * 3600) = -0.1."""
    import json

    from bms_core.oracle.physical import load_plant_csv
    from bms_core.oracle.plant_validity import evaluate_plant_validity
    from bms_core.report.render import plot_run

    run = _write_run(tmp_path / "RUN-SOC")
    rec = json.loads((run / "run_record.json").read_text(encoding="utf-8"))
    assert plot_run(run, rec, None)
    fig = figures[-1]
    assert len(fig) == 6 and [a["ylabel"] for a in fig] == ["V", "A", "degC", "SOC", "trip", "FET"]
    temperature = {label: values for label, _, values in fig[2]["lines"]}
    assert set(temperature["temperature seen by DUT"]) == {25.0}
    assert temperature["pack temperature (fixed: no thermal model)"] == [25.0, 25.0]      # the job's pack.temperature_c
    soc = _soc_axes(fig)
    assert "stage capacity 5.000 Ah x Np 2" in soc["title"]
    lines = {label: (x, y) for label, x, y in soc["lines"]}
    assert set(lines) == {"group 1", "group 2"}
    for label, s0 in (("group 1", 0.6), ("group 2", 0.5)):
        x, y = lines[label]
        assert x[0] == 0.0 and x[-1] == 360.0
        assert y[0] == pytest.approx(s0, abs=1e-12) and y[-1] == pytest.approx(s0 - 0.1, abs=1e-12)
    # the same numbers as the plant validity gate's own evaluation of this run
    validity = {"rule": "strict-per-bin v2", "map": [{"soc_lo": 0.0, "soc_hi": 1.0, "c_rate_lo": -5.0, "c_rate_hi": 5.0}],
                "temperature_c": [25, 25]}
    env = evaluate_plant_validity(validity, 5.0, json.loads((run / "job.json").read_text()), load_plant_csv(run / "plant.csv"))
    drawn = [v for _, _, y in soc["lines"] for v in y]
    assert env["measured"]["soc"] == [pytest.approx(min(drawn), abs=1e-4), pytest.approx(max(drawn), abs=1e-4)]


def test_plot_run_soc_matches_the_gate_on_a_logged_closed_loop_run(figures):
    """On a real closed-loop run of the capability check (2S4P, stage S5, charging): the panel's extremes equal the SOC
    range the plant validity gate measured for that run."""
    import json

    from bms_core.report.render import plot_run
    from bms_core.tier_b import run_plant_envelope

    run = EVIDENCE_K1 / "K1-F-V-FROZEN"
    rec = json.loads((run / "run_record.json").read_text(encoding="utf-8-sig"))
    assert plot_run(run, rec, None)
    soc = _soc_axes(figures[-1])
    drawn = [v for _, _, y in soc["lines"] for v in y]
    env = run_plant_envelope(run)
    assert env["measured"]["soc"] == [pytest.approx(min(drawn), abs=1e-4), pytest.approx(max(drawn), abs=1e-4)]
    assert sorted(label for label, _, _ in soc["lines"]) == ["group 1", "group 2"]


def test_plot_run_marks_unequal_cells_and_skips_runs_without_a_plant(tmp_path, figures):
    import json

    from bms_core.report.render import plot_run

    run = _write_run(tmp_path / "RUN-UNEQUAL", initial_soc=((0.6, 0.55), (0.5, 0.5)))
    assert plot_run(run, json.loads((run / "run_record.json").read_text()), None)
    soc = _soc_axes(figures[-1])
    assert "currents circulate and this is no bound" in soc["title"]
    assert {label for label, _, _ in soc["lines"]} == {"group 1 (cells from SOC 0.55)", "group 1 (cells from SOC 0.6)",
                                                       "group 2 (cells from SOC 0.5)"}
    tier_a = _write_run(tmp_path / "RUN-TIER-A", plant=False, tier="A")
    assert plot_run(tier_a, json.loads((tier_a / "run_record.json").read_text()), None)
    assert [a["ylabel"] for a in figures[-1]] == ["V", "A", "degC", "trip", "FET"]
    assert not [a for a in figures[-1] if SOC_LABEL in a["title"]]
    assert [label for label, _, _ in figures[-1][2]["lines"]] == ["temperature seen by DUT"]   # a host run has no pack


def test_plot_run_lists_groups_in_numeric_order(tmp_path, figures):
    import json

    from bms_core.report.render import plot_run

    run = _write_run(tmp_path / "RUN-11S", initial_soc=tuple((0.5, 0.5) for _ in range(11)))
    assert plot_run(run, json.loads((run / "run_record.json").read_text()), None)
    fig = figures[-1]
    want = [f"group {k}" for k in range(1, 12)]
    assert [label for label, _, _ in fig[0]["lines"]][:11] == want           # group voltages: 1, 2, ..., 10, 11
    assert [label for label, _, _ in _soc_axes(fig)["lines"]] == want


def test_results_page_and_report_show_the_derived_soc(tmp_path, ui_dir, figures):
    """Page ⑥ (any run folder by path) and the HTML report both draw the run plot with the derived SOC panel."""
    from bms_core.report import build_report

    run = _write_run(tmp_path / "RUN-PAGE6")
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _page(at, "⑥ Results")
    at.text_input(key="results_path").set_value(str(run)).run()
    _details(at)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not at.exception
    assert "SCN-SOC-PANEL" in _texts(at.subheader)
    assert "derived from the logged pack current" in _texts(at.caption)
    assert any(SOC_LABEL in a["title"] for a in figures[-1])

    n = len(figures)
    out = tmp_path / "report.html"
    build_report(out=out, runs=[run], reqset=ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml")
    assert out.exists() and "SCN-SOC-PANEL" in out.read_text(encoding="utf-8")
    assert any(SOC_LABEL in a["title"] for fig in figures[n:] for a in fig)


# ----------------------------------------------------------------------------- review findings of 2026-11-08: run, results, report
DLL_V2 = ROOT / "build" / "dut_v2" / "bms_dut_v2.dll"
DLL_V1_AS_V2 = ROOT / "build" / "dut_v1_as_v2" / "bms_dut_v2.dll"
needs_builtin_dlls = pytest.mark.skipif(not (DLL_V2.is_file() and DLL_V1_AS_V2.is_file()),
                                        reason="the built-in DUT DLLs are not built (tools/build_dut_dll.ps1)")


def _with_scenarios(*ids: str) -> AppTest:
    from bms_core.scenarios import ScenarioSpec

    at = AppTest.from_file(str(APP), default_timeout=300)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.session_state["selected_specs"] = [ScenarioSpec.load(ROOT / "scenarios" / "examples" / f"{s}.yaml") for s in ids]
    at.run()
    assert not at.exception, at.exception
    return at


@needs_builtin_dlls
def test_tier_a_result_message_follows_the_verdicts(ui_dir):
    """A Tier A suite with FAILs was shown in a green success box as a raw dict ("{'PASS': 52, 'FAIL': 8} -> ..."), also at
    demo step 7 (the v1 DUT's 14 FAILs). Now a FAIL is an error box that says how many scenarios FAIL, the counts read
    '46 PASS, 14 FAIL', and only an all-PASS suite is a success."""
    at = AppTest.from_file(str(APP), default_timeout=300)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _page(at, "④ Scenarios")
    at.multiselect[0].set_value(["THR", "TIM"]).run()
    next(b for b in at.button if b.label.startswith("Generate")).click().run()
    _page(at, "⑤ Run")
    next(b for b in at.button if b.label == "Run Tier A selection").click().run()
    assert not at.exception, at.exception
    counts = at.session_state["suite_results"][-1]["counts"]
    n = sum(counts.values())
    assert counts == {"PASS": n}, counts
    assert f"All {n} scenarios PASS" in _texts(at.success) and not _texts(at.error)

    _page(at, "② Firmware (DUT)")
    at.radio(key="dut_radio").set_value("a shipped example (for a first try, and as a reference)").run()          # the examples stand behind one choice since 2026-11-24
    at.radio(key="dut_example").set_value("v1 example behind the v2 adapter (dut/Core)").run()
    _page(at, "⑤ Run")
    next(b for b in at.button if b.label == "Run Tier A selection").click().run()
    assert not at.exception, at.exception
    counts = at.session_state["suite_results"][-1]["counts"]
    assert counts.get("FAIL"), counts                     # the v1 DUT has no OT / UT channel
    err = _texts(at.error)
    assert f"{counts['FAIL']} of {n} scenarios FAIL: v1 example behind the v2 adapter does not meet the requirements" in err
    assert f"{counts['PASS']} PASS, {counts['FAIL']} FAIL" in err and "{'PASS'" not in err
    assert not _texts(at.success)
    # the suite folder says which DUT of the UI the suite judged (the suite file names only the DLL and its hash)
    import json

    last = at.session_state["suite_results"][-1]
    ui_suite = json.loads((Path(last["path"]).parent / "ui_suite.json").read_text(encoding="utf-8"))
    assert ui_suite["dut_label"] == "v1 example behind the v2 adapter" and ui_suite["dut_kind"] == "builtin"
    assert Path(ui_suite["dll"]) == DLL_V1_AS_V2 and ui_suite["dll_sha256"] and ui_suite["scenarios"] == n
    _page(at, "⑥ Results")
    assert f"{counts['PASS']} PASS, {counts['FAIL']} FAIL · v1 example behind the v2 adapter" in _texts(at.markdown)


def test_run_page_says_that_page_1_replaces_a_scenarios_own_pack(ui_dir):
    """A closed-loop job queued on page ⑤ takes the pack of page ① in place of the scenario's own pack (G16), including a
    stage the scenario pins; the page did not say so, and demo step 5 queued SCN-COV-CL-301 (S3) to narrate its S3 run.
    Now page ⑤ names the pack every queued run uses and warns per scenario that pins another one."""
    at = _with_scenarios("SCN-COV-CL-301", "SCN-OCD-CL-302")
    _page(at, "⑤ Run")
    pack = at.session_state["pack"]
    caps = _texts(at.caption)
    assert (f"Closed-loop runs use the pack of page ①: 3S4P, cell stage {pack['cell_stage']}, 25 °C, initial SOC per group "
            "0.99, 0.93, 0.9, deviation seed 1. It replaces each scenario's own pack section") in caps
    warn = _texts(at.warning)
    w301 = next(line for line in warn.splitlines() if line.startswith("SCN-COV-CL-301 pins its own pack"))
    assert f"cell stage S3 (page ①: {pack['cell_stage']})" in w301
    assert "initial SOC [[0.98, 0.98, 0.98, 0.98], [0.93, 0.93, 0.93, 0.93], [0.9, 0.9, 0.9, 0.9]]" in w301
    assert "deviations capacity_pct, r0_pct, rc_pct, tau_pct (its own values; page ①: seed draws)" in w301
    assert "SCN-OCD-CL-302 pins its own pack, which page ① replaces in a queued run: cell stage S3" in warn


def test_run_page_blocks_the_closed_loop_when_matlab_is_missing(ui_dir, monkeypatch, tmp_path):
    """Without MATLAB, a queued job ended DONE / INCONCLUSIVE / SIMULATION_ERROR with an empty error column, and page ⑤
    still said 'engine: matlab -batch'. Now the page says that MATLAB is missing and starts no closed-loop run."""
    import bms_core.adapters

    missing = tmp_path / "no_matlab" / "matlab.exe"
    monkeypatch.setenv("BMS_MATLAB_EXE", str(missing))
    monkeypatch.setattr(bms_core.adapters, "shared_sessions", lambda: [])
    at = _with_scenarios("SCN-COV-CL-301")
    _page(at, "⑤ Run")
    assert f"engine: none: MATLAB R2026a not found at {missing} (set BMS_MATLAB_EXE)" in _texts(at.caption)
    assert f"Closed-loop runs cannot start: MATLAB R2026a not found at {missing}" in _texts(at.error)
    assert next(b for b in at.button if b.label == "Start").disabled


def test_jobs_table_shows_the_engine_error(ui_dir, monkeypatch, tmp_path):
    """A job whose engine failed shows the engine's error in the jobs table (it was only in the run record)."""
    import bms_core.run_ids
    import bms_core.tier_b

    why = f"MatlabNotFound: MATLAB R2026a not found at {tmp_path / 'm.exe'} (set BMS_MATLAB_EXE)"
    calls: list[str] = []

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel=None, **kw):
        calls.append(spec.id)
        return {"engine": {"engine_status": "error", "error": why, "adapter_exception": "MatlabNotFound"},
                "results": {"verdict": "INCONCLUSIVE", "checks": [{"check_id": "CHK-ENGINE", "req_id": "REQ-COV-TRIP-01",
                                                                    "verdict": "INCONCLUSIVE", "reason_code": "SIMULATION_ERROR",
                                                                    "reason": why}]}}

    monkeypatch.setattr(bms_core.tier_b, "run_tier_b", fake_run_tier_b)
    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", lambda root: tmp_path / "runs" / f"RUN-T-{len(calls)}")
    monkeypatch.setenv("BMS_MATLAB_EXE", sys.executable)     # the run page queues only when a MATLAB executable exists
    at = _with_scenarios("SCN-COV-CL-301")
    _page(at, "⑤ Run")
    next(b for b in at.button if b.label == "Start").click().run()
    back = [b for b in at.button if b.label == "← Run settings"]       # Start opens the live view of page ⑤ (2026-12-03)
    if back:
        back[0].click().run()
    deadline, row = time.time() + 60, None
    while row is None and time.time() < deadline:
        time.sleep(0.2)
        at.run()
        table = next((d.value for d in at.dataframe if "job" in d.value.columns), None)
        if table is not None:
            mine = table[table["error"].astype(str).str.contains(str(tmp_path / "m.exe"), regex=False)]   # the runner is shared
            row = mine.iloc[-1] if len(mine) and mine.iloc[-1]["status"] == "DONE" else None
    assert row is not None, "the job did not show up as DONE with its engine error"
    assert row["error"] == why and "SIMULATION_ERROR" in row["reasons"]


@needs_builtin_dlls
def test_builtin_dll_without_a_build_record_says_what_is_known(ui_dir, tmp_path, monkeypatch):
    """A built-in DLL without a build_record.json was captioned 'no build record next to the DLL' and then 'build record
    of the older build script', which contradicted it. A DLL without a record now gets its own text (or, when the DUT
    check refuses such a DLL, the INCONCLUSIVE warning), never the older-script text."""
    import shutil

    import bms_core.harness_a.dll_runner as dll_runner

    dll = tmp_path / "dut_v2" / "bms_dut_v2.dll"
    dll.parent.mkdir(parents=True)
    shutil.copy2(DLL_V2, dll)
    monkeypatch.setattr(dll_runner, "DEFAULT_DLL_V2", dll)
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _page(at, "② Firmware (DUT)")
    text = _texts(at.caption) + "\n" + _texts(at.warning)
    assert "older build script" not in text
    state = next(m.value for m in at.metric if m.label == "Tier A DLL")
    if state == "judged":
        assert "Interface: not checked: without a build record" in text
    else:
        assert state.startswith("INCONCLUSIVE") and "never PASS or FAIL" in _texts(at.warning)


def test_results_page_shortens_a_long_basis(tmp_path, ui_dir):
    """The caption under a run's title printed the whole basis, 4.5 kB of failing hold-out bins for the S3 runs of the
    demo. Now it keeps the first sentence of a long entry and the full text is in an expander."""
    import json

    run = _write_run(tmp_path / "RUN-BASIS")
    rec = json.loads((run / "run_record.json").read_text(encoding="utf-8"))
    long_basis = ("S3: validity map EMPTY, no SOC bin is validated. Failing counted (hold-out, bin) pairs: "
                  + "; ".join(["H1 SOC [0.0, 0.1): RMSE 125.54 mV > 20 mV; max 243.25 mV > 50 mV"] * 60))
    rec["results"]["basis"] = ["assumed", long_basis]
    (run / "run_record.json").write_text(json.dumps(rec), encoding="utf-8")
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _page(at, "⑥ Results")
    at.text_input(key="results_path").set_value(str(run)).run()
    _details(at)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not at.exception
    cap = next(str(c.value) for c in at.caption if str(c.value).startswith("verifies"))
    assert "basis assumed, S3: validity map EMPTY, no SOC bin is validated. (full text below)" in cap
    assert len(cap) < 400 and "Failing counted" not in cap
    assert [e for e in at.expander if e.label == "Basis of the verdict (full text)"]
    assert long_basis in [str(t.value) for t in at.text]


def test_report_page_takes_the_suites_of_one_dut_by_default(tmp_path, ui_dir):
    """A report built on ⑦ added every Tier A suite of the session (four DUTs at that point of the demo) into one set of
    totals and traceability. Now the page lets the user choose the session suites, offers the suites of the latest suite's
    DUT by default, names each suite's DUT and warns when the chosen suites judge different DUTs."""
    import json

    def suite(name: str, dut: str, counts: dict) -> dict:
        p = tmp_path / name / "suite_result.json"
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"counts": counts}), encoding="utf-8")
        return {"path": p, "counts": counts, "dut": dut, "rows": [], "by_family": {}}

    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    at.session_state["suite_results"] = [suite("SUITE-ui-1", "native v2 example", {"PASS": 60}),
                                         suite("SUITE-ui-2", "team firmware 0123456789ab (bad)", {"PASS": 52, "FAIL": 8}),
                                         suite("SUITE-ui-3", "team firmware 0123456789ab (bad)", {"INCONCLUSIVE": 72})]
    _page(at, "⑦ Report")
    pick = next(m for m in at.multiselect if m.label.startswith("Tier A suites of this session to include"))
    assert pick.value == [1, 2]
    assert "SUITE-ui-2 · team firmware 0123456789ab (bad) · 52 PASS, 8 FAIL" in pick.options
    assert not [w for w in at.warning if "different DUTs" in str(w.value)]
    cli = next(c for c in at.checkbox if c.label.startswith("Also include the latest command-line suite"))
    assert cli.value is False                             # session suites are chosen: the command-line suite is opt-in
    pick.set_value([0, 1, 2]).run()
    assert not at.exception
    assert ("The chosen session suites judge 2 different DUTs (native v2 example; team firmware 0123456789ab (bad))"
            in _texts(at.warning))
