"""BMS SILS - Streamlit front end.

Pages follow the demo flow: pack -> firmware (DUT) -> requirements & DUT thresholds ->
scenarios -> run -> results -> report. All verification logic lives in bms_core; this
file only collects inputs, starts runs and shows evidence. MATLAB (Tier B) runs in a
background worker through ``matlab -batch``; Tier A runs in-process.

    py -3.12 -m streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bms_core.dut_config import derive_dut_config  # noqa: E402
from bms_core.evidence import run_suite  # noqa: E402
from bms_core.evidence.suite import latest_suite_file  # noqa: E402
from bms_core.run_ids import new_run_dir  # noqa: E402
from bms_core.generator import generate  # noqa: E402
from bms_core.generator_b import available_stages, default_stage, load_spread, load_stage_plant, shipped_stage  # noqa: E402
from bms_core.oracle.plant_validity import validity_text  # noqa: E402
from bms_core.harness_a import DutConfig  # noqa: E402
from bms_core.harness_a.dll_runner import CHANNELS_V2, DEFAULT_DLL_V1_AS_V2, DEFAULT_DLL_V2  # noqa: E402
from bms_core.report import build_report  # noqa: E402
from bms_core.report.render import plot_run, reqset_context  # noqa: E402
from bms_core.requirements import load_requirement_set, oracle_view  # noqa: E402
from bms_core.scenarios import Fault, ScenarioSpec  # noqa: E402
from bms_core.tier_b import run_tier_b  # noqa: E402

st.set_page_config(page_title="BMS SILS", page_icon="🔋", layout="wide")
UI_DIR = ROOT / "runs" / "ui"
UI_DIR.mkdir(parents=True, exist_ok=True)
PAGES = ["① Pack & cell", "② Firmware (DUT)", "③ Requirements & thresholds", "④ Scenarios", "⑤ Run", "⑥ Results", "⑦ Report"]
DUT_CHOICES = {
    "native v2 example (dut/examples/protection_v2)": {"desc": ROOT / "dut" / "dut_v2_example.json", "dll": DEFAULT_DLL_V2},
    "v1 example behind the v2 adapter (dut/Core)": {"desc": ROOT / "dut" / "dut_v1_as_v2.json", "dll": DEFAULT_DLL_V1_AS_V2},
}
BADGE = {"PASS": "🟢 PASS", "FAIL": "🔴 FAIL", "INCONCLUSIVE": "🟡 INCONCLUSIVE"}


# ----------------------------------------------------------------------------- background Tier B worker
class JobRunner:
    """One worker thread, one MATLAB at a time; the UI only reads the job dicts."""

    def __init__(self):
        self.jobs: list[dict] = []
        self.lock = threading.Lock()
        self.thread: threading.Thread | None = None

    def submit(self, spec: ScenarioSpec, reqset_path: Path, dut_desc: dict, dut_params: dict, out_root: Path) -> dict:
        job = {"id": f"{spec.id}@{datetime.now().strftime('%H%M%S')}", "spec": spec, "reqset": Path(reqset_path),
               "dut_desc": dut_desc, "dut_params": dut_params, "out_root": Path(out_root), "status": "QUEUED",
               "cancel": threading.Event(), "record": None, "out_dir": None, "error": "", "submitted": time.time()}
        with self.lock:
            self.jobs.append(job)
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._worker, daemon=True)
                self.thread.start()
        return job

    def cancel(self, job_id: str) -> None:
        with self.lock:
            for j in self.jobs:
                if j["id"] == job_id and j["status"] in ("QUEUED", "RUNNING"):
                    j["cancel"].set()
                    if j["status"] == "QUEUED":
                        j["status"] = "CANCELLED"

    def _worker(self) -> None:
        while True:
            with self.lock:
                job = next((j for j in self.jobs if j["status"] == "QUEUED"), None)
                if job is None:
                    return
                job["status"] = "RUNNING"
            try:
                rs = load_requirement_set(job["reqset"])
                out_dir = new_run_dir(job["out_root"])      # never reuses an id (bms_core/run_ids.py), as the CLI
                job["out_dir"] = out_dir
                rec = run_tier_b(job["spec"], rs, job["dut_desc"], job["dut_params"], out_dir=out_dir, cancel=job["cancel"])
                job["record"] = rec
                job["status"] = "CANCELLED" if rec["engine"].get("engine_status") == "cancelled" else "DONE"
            except Exception as e:  # noqa: BLE001 - surfaced in the UI
                job["status"] = "FAILED"
                job["error"] = f"{type(e).__name__}: {e}"


@st.cache_resource
def get_runner() -> JobRunner:
    return JobRunner()


# ----------------------------------------------------------------------------- helpers
def _init_state() -> None:
    s = st.session_state
    s.setdefault("reqset_path", ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml")
    if "pack" not in s:
        spread = load_spread()
        s["pack"] = {"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": [0.99, 0.93, 0.90], "cell_stage": default_stage(),
                     "seed": 1, "capacity_spread_pct": spread["capacity_pct_std"], "r0_spread_pct": spread["r0_pct_std"],
                     "rc_spread_pct": spread["rc_pct_std"], "tau_spread_pct": spread["tau_pct_std"]}
    s.setdefault("dut_choice", list(DUT_CHOICES)[0])
    s.setdefault("dut_params", None)
    s.setdefault("selected_specs", [])
    s.setdefault("suite_results", [])


def _reqset():
    return load_requirement_set(st.session_state.reqset_path)


def _recommended_params(rs) -> dict | None:
    p = st.session_state.pack
    try:
        return derive_dut_config(rs, temperature_c=p["temperature_c"], np_cells=p["np"])
    except ValueError as e:
        st.warning(f"No complete recommendation for these conditions: {e}")
        return None


def _deviation_matrices(pack: dict) -> dict:
    import numpy as np
    rng = np.random.default_rng(int(pack["seed"]))
    ns, np_ = int(pack["ns"]), int(pack["np"])
    draw = lambda sigma: np.round(rng.normal(0.0, float(sigma), (ns, np_)), 2).tolist()
    # same draw order as the generator (capacity, R0, RC resistance, RC time constant)
    cap, r0 = draw(pack["capacity_spread_pct"]), draw(pack["r0_spread_pct"])
    rc, tau = draw(pack.get("rc_spread_pct", 0.0)), draw(pack.get("tau_spread_pct", 0.0))
    return {"capacity_pct": cap, "r0_pct": r0, "ocv_pct": 0, "rc_pct": rc, "tau_pct": tau}


def _pack_section(pack: dict) -> dict:
    ns, np_ = int(pack["ns"]), int(pack["np"])
    soc = [[float(pack["initial_soc"][k % len(pack["initial_soc"])])] * np_ for k in range(ns)]
    sec = {"ns": ns, "np": np_, "cell_stage": pack["cell_stage"], "initial_soc": soc,
           "temperature_c": float(pack["temperature_c"]), "deviation": _deviation_matrices(pack)}
    # initial hysteresis state: only for a stage with the hysteresis model (elsewhere the engine would ignore it with a
    # warning); None = the plant file's hysteresis.initial_state
    h0 = pack.get("initial_hysteresis_state")
    if h0 is not None and load_stage_plant(pack["cell_stage"]).has_hysteresis:
        sec["initial_hysteresis_state"] = float(h0)
    return sec


HYST_CHOICES = {"plant file default": None, "+1: charge branch": 1.0, "0: central OCV": 0.0, "-1: discharge branch": -1.0}


def _hysteresis_input(p: dict, stage_plant) -> None:
    """Initial hysteresis state of every cell (stages with the one-state hysteresis model only), shown with what it means."""
    if not stage_plant.has_hysteresis:
        p["initial_hysteresis_state"] = None
        return
    labels = list(HYST_CHOICES)
    cur = p.get("initial_hysteresis_state")
    idx = next((k for k, v in enumerate(HYST_CHOICES.values()) if v == cur), 0)
    choice = st.selectbox("Initial hysteresis state of every cell", labels, index=idx,
                          help="h in [-1, 1]: the rested cell voltage is OCV + h x Mmax(SOC); h moves towards +1 while charging "
                               "and towards -1 while discharging, and holds at rest")
    p["initial_hysteresis_state"] = HYST_CHOICES[choice]
    h = stage_plant.hyst_initial_state if p["initial_hysteresis_state"] is None else p["initial_hysteresis_state"]
    mmax = stage_plant.hyst_max_v
    st.caption(f"Stage {stage_plant.stage} has the one-state OCV hysteresis ({stage_plant.hyst_model}, Mmax "
               f"{1e3 * float(min(mmax)):.0f}..{1e3 * float(max(mmax)):.0f} mV over SOC). Closed-loop runs queued here start every "
               f"cell at h0 = {h:+g}" + (" (the plant file's hysteresis.initial_state)" if p["initial_hysteresis_state"] is None else "")
               + ", whatever the SOC history; the generated scenarios (generate-b) set it per scenario to the branch of their "
                 "current, but this page's pack section replaces their pack.")


def _dut_params() -> dict | None:
    if st.session_state.dut_params is None:
        rec = _recommended_params(_reqset())
        if rec is not None:
            st.session_state.dut_params = rec
    return st.session_state.dut_params


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else "not built"


def _run_dirs() -> list[Path]:
    return sorted((p for p in (ROOT / "runs").glob("RUN-*") if (p / "run_record.json").exists()), reverse=True)


# ----------------------------------------------------------------------------- pages
def page_pack() -> None:
    st.header("① Pack & cell")
    st.caption("LG INR21700-M50T cell: S0 = datasheet baseline, S1, S2, ... = stages identified on public M50T data "
               "(one engine/plant/m50t_<stage>.json each). Ns x Np pack with per-cell deviations and per-group initial SOC; "
               "temperature is a fixed input (decision ②).")
    p = st.session_state.pack
    c1, c2, c3, c4 = st.columns(4)
    p["ns"] = c1.number_input("Ns (series groups)", 1, 16, int(p["ns"]))
    p["np"] = c2.number_input("Np (parallel cells)", 1, 8, int(p["np"]))
    p["temperature_c"] = c3.number_input("Cell temperature [°C]", -40.0, 80.0, float(p["temperature_c"]), step=1.0)
    stages = available_stages()
    current = p["cell_stage"] if p["cell_stage"] in stages else default_stage()
    p["cell_stage"] = c4.selectbox("Cell parameter stage", stages, index=stages.index(current),
                                   help="S0 plus every stage with an engine/plant/m50t_<stage>.json file (default: the shipped "
                                        "stage of engine/plant/shipped_stage.json, fallback S3)")
    stage_plant = load_stage_plant(p["cell_stage"], temperature_c=float(p["temperature_c"]))
    shipped = shipped_stage()
    ship_txt = (f" Shipped stage: {shipped['stage']} ({shipped.get('rule', '')})." if shipped else "")
    st.caption(f"Stage {p['cell_stage']}: {stage_plant.capacity_ah:.3f} Ah per cell ({stage_plant.source}); "
               f"{validity_text(stage_plant.validity)}. A run is inside only when every plant sample is in a validated SOC bin "
               "with its per-cell C-rate in that bin's range; outside it only the plant-dependent outcome bounds become "
               "INCONCLUSIVE, trip verdicts are not gated." + ship_txt)
    _hysteresis_input(p, stage_plant)
    soc_text = st.text_input("Initial SOC per group (comma separated, cycled over Ns)", ",".join(str(x) for x in p["initial_soc"]))
    try:
        p["initial_soc"] = [float(x) for x in soc_text.split(",") if x.strip()]
    except ValueError:
        st.error("initial SOC must be numbers")
    c1, c2, c3, c4, c5 = st.columns(5)
    p["seed"] = c1.number_input("Deviation seed", 0, 10_000, int(p["seed"]))
    p["capacity_spread_pct"] = c2.number_input("Capacity spread σ [%]", 0.0, 10.0, float(p["capacity_spread_pct"]), step=0.5)
    p["r0_spread_pct"] = c3.number_input("R0 spread σ [%]", 0.0, 20.0, float(p["r0_spread_pct"]), step=0.5)
    p["rc_spread_pct"] = c4.number_input("RC resistance spread σ [%]", 0.0, 20.0, float(p.get("rc_spread_pct", 0.0)), step=0.5)
    p["tau_spread_pct"] = c5.number_input("RC time constant spread σ [%]", 0.0, 20.0, float(p.get("tau_spread_pct", 0.0)), step=0.5)
    sec = _pack_section(p)
    st.subheader("Resulting pack section (used by every Tier B run)")
    st.dataframe(pd.DataFrame(sec["deviation"]["capacity_pct"], index=[f"group {k+1}" for k in range(sec["ns"])],
                              columns=[f"cell {j+1} cap %" for j in range(sec["np"])]), use_container_width=True)
    st.json({k: v for k, v in sec.items() if k != "deviation"}, expanded=False)


def page_firmware() -> None:
    st.header("② Firmware (DUT)")
    st.caption("The DUT is the protection policy layer: pure C behind the v2 entry `bms_dut_step_v2` (docs/dut_interface.md). "
               "HAL / AFE drivers are out of scope.")
    choice = st.radio("DUT under test", list(DUT_CHOICES), index=list(DUT_CHOICES).index(st.session_state.dut_choice))
    st.session_state.dut_choice = choice
    d = DUT_CHOICES[choice]
    desc = json.loads(d["desc"].read_text(encoding="utf-8"))
    ok = all((ROOT / s).exists() for s in desc["sources"])
    has_entry = any(desc["entry"] in (ROOT / s).read_text(encoding="utf-8", errors="replace") for s in desc["sources"] if (ROOT / s).exists())
    c1, c2, c3 = st.columns(3)
    c1.metric("sources present", "yes" if ok else "no")
    c2.metric(f"entry `{desc['entry']}` found", "yes" if has_entry else "no")
    c3.metric("Tier A DLL sha256", _sha(d["dll"]))
    st.code("\n".join(desc["sources"] + ["include: " + i for i in desc["include_dirs"]]), language="text")
    if st.button("Build DUT DLLs (tools/build_dut_dll.ps1, MSVC)"):
        with st.spinner("building..."):
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "tools" / "build_dut_dll.ps1")],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT, timeout=600)
        st.code((r.stdout + r.stderr)[-3000:], language="text")
        st.success("built") if r.returncode == 0 else st.error(f"build failed (exit {r.returncode})")
    st.info("Team firmware: put the sources in a folder exposing `bms_dut_step_v2`, add a descriptor JSON like "
            "`dut/dut_v2_example.json`, and build it with the same script (a build/interface failure is reported as INCONCLUSIVE, never FAIL).")


def page_requirements() -> None:
    st.header("③ Requirements & DUT thresholds")
    files = sorted((ROOT / "requirements").glob("REQSET-*.yaml"))
    names = [f.name for f in files]
    cur = Path(st.session_state.reqset_path).name
    sel = st.selectbox("Requirement set (the oracle source)", names, index=names.index(cur) if cur in names else 0)
    if files[names.index(sel)] != Path(st.session_state.reqset_path):
        st.session_state.reqset_path = files[names.index(sel)]
        st.session_state.dut_params = None
    rs = _reqset()
    ctx = reqset_context(Path(st.session_state.reqset_path))
    summ = rs.summary()
    st.caption(f"{rs.id} v{rs.version} · sha256 {rs.sha256[:12]} · {summ['count']} requirements · status {summ['by_status']}")
    st.dataframe(pd.DataFrame(ctx["rows"])[["id", "title", "channel", "kind", "spec", "status"]], use_container_width=True, hide_index=True)

    st.subheader("DUT configuration (thresholds and delays handed to the firmware)")
    st.caption("Empty / reset = recommended values derived from the requirement set at the pack temperature and Np. "
               "This is DUT data: the oracle never reads it. If you change a value away from the requirement, "
               "the oracle will (correctly) report the mismatch as FAIL.")
    params = _dut_params()
    if params is None:
        return
    rows = []
    for i, ch in enumerate(CHANNELS_V2):
        rows.append({"channel": ch, "trip": params["thresholds"][2 * i], "recovery": params["thresholds"][2 * i + 1],
                     "trip ticks": params["delays"][2 * i], "recovery ticks": params["delays"][2 * i + 1]})
    edited = st.data_editor(pd.DataFrame(rows), hide_index=True, use_container_width=True, num_rows="fixed", key="dut_editor")
    c1, c2, c3 = st.columns(3)
    if c1.button("Reset to recommended"):
        st.session_state.dut_params = _recommended_params(rs)
        st.rerun()
    if c2.button("Save as DUT configuration"):
        thr, dly = [], []
        for _, r in edited.iterrows():
            thr += [float(r["trip"]), float(r["recovery"])]
            dly += [int(r["trip ticks"]), int(r["recovery ticks"])]
        params = {**params, "thresholds": thr, "delays": dly, "edited_in_ui": datetime.now().isoformat(timespec="seconds")}
        st.session_state.dut_params = params
        (UI_DIR / "dut_params_ui.json").write_text(json.dumps(params, indent=2), encoding="utf-8")
        st.success(f"saved runs/ui/dut_params_ui.json  (derived from {params.get('derived_from', {}).get('reqset', '?')})")
    c3.download_button("Download dut_params.json", json.dumps(params, indent=2), file_name="dut_params.json")


def page_scenarios() -> None:
    st.header("④ Scenarios")
    rs = _reqset()
    p = st.session_state.pack
    tabs = st.tabs(["Examples (Tier A + closed loop)", "Generated families (Tier A)", "Fault injection"])
    with tabs[0]:
        ex = sorted((ROOT / "scenarios" / "examples").glob("*.yaml"))
        specs = [ScenarioSpec.load(f) for f in ex]
        df = pd.DataFrame([{"use": s.id in {x.id for x in st.session_state.selected_specs}, "id": s.id, "tier": s.tier,
                            "verifies": ", ".join(s.verifies), "expect": s.expect, "title": s.title} for s in specs])
        edited = st.data_editor(df, hide_index=True, use_container_width=True, disabled=["id", "tier", "verifies", "expect", "title"], key="ex_editor")
        chosen = {r["id"] for _, r in edited.iterrows() if r["use"]}
        keep = [s for s in st.session_state.selected_specs if s.generator.get("family") != "CL" and s.id not in {x.id for x in specs}]
        st.session_state.selected_specs = keep + [s for s in specs if s.id in chosen]
    with tabs[1]:
        fams = st.multiselect("Families", ["THR", "TIM", "REC", "CYCLE", "INT", "SENS", "COMB", "FS"], default=["THR", "TIM", "FS"])
        if st.button("Generate from the requirement set"):
            trips = rs.applicable_trips(temperature_c=p["temperature_c"], np_cells=p["np"], tier="A")
            reqs = [oracle_view(r) for r in trips] + [oracle_view(r) for r in rs.requirements if r.usable and r.kind == "fail_safe"]
            gen = generate(reqs, families=fams)
            others = [s for s in st.session_state.selected_specs if not s.generator.get("family") in {"THR", "TIM", "REC", "CYCLE", "INT", "SENS", "COMB", "FS"}]
            st.session_state.selected_specs = others + gen
            st.success(f"{len(gen)} scenarios generated and selected")
    with tabs[2]:
        st.caption("Add one sensor fault to every selected closed-loop (Tier B) scenario; Tier A faults are generated by the SENS family.")
        c1, c2, c3, c4, c5 = st.columns(5)
        ftype = c1.selectbox("type", ["none", "offset", "frozen", "dropout_nan", "quantize", "noise"])
        fsig = c2.selectbox("signal", ["max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c"])
        t0 = c3.number_input("from [s]", 0.0, 600.0, 2.0)
        t1 = c4.number_input("to [s]", 0.0, 600.0, 10.0)
        val = c5.number_input("value / step / sigma", -100.0, 100.0, 0.0)
        if st.button("Apply to selected closed-loop scenarios") and ftype != "none":
            ts = rs.ts_s
            for s in st.session_state.selected_specs:
                if s.tier == "B":
                    s.faults = [f for f in s.faults if f.signal != fsig] + [Fault(ftype, fsig, int(t0 / ts), int(t1 / ts), value=val)]
            st.success("fault added")
    sel = st.session_state.selected_specs
    st.subheader(f"Selected: {len(sel)} scenario(s) · Tier A {sum(s.tier == 'A' for s in sel)} · closed loop {sum(s.tier == 'B' for s in sel)}")
    if sel:
        st.dataframe(pd.DataFrame([{"id": s.id, "tier": s.tier, "expect": s.expect, "verifies": ", ".join(s.verifies),
                                    "faults": ", ".join(f"{f.type}@{f.signal}" for f in s.faults)} for s in sel]), hide_index=True, use_container_width=True)


def page_run() -> None:
    st.header("⑤ Run")
    rs = _reqset()
    params = _dut_params()
    d = DUT_CHOICES[st.session_state.dut_choice]
    sel = st.session_state.selected_specs
    tier_a = [s for s in sel if s.tier == "A"]
    tier_b = [s for s in sel if s.tier == "B"]
    st.caption(f"Requirement set {rs.id} · DUT {st.session_state.dut_choice} · "
               f"DUT config {'recommended' if params and 'edited_in_ui' not in params else 'edited in UI'}")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader(f"Tier A ({len(tier_a)} scenarios, DUT DLL, instant)")
        if st.button("Run Tier A selection", disabled=not tier_a or params is None):
            if not d["dll"].exists():
                st.error(f"DLL not built: {d['dll']}")
            else:
                cfg = DutConfig.from_flat(params["thresholds"], params["delays"])
                out = UI_DIR / f"SUITE-ui-{datetime.now().strftime('%Y%m%d-%H%M%S')}" / "suite_result.json"
                with st.spinner("running..."):
                    sr = run_suite(tier_a, rs, cfg, d["dll"], out=out)
                st.session_state.suite_results.append({"path": out, "counts": sr.counts, "by_family": sr.by_family(),
                                                       "rows": [{"id": r.scenario_id, "family": r.family, "variant": r.variant,
                                                                 "verdict": r.verdict, "reasons": ", ".join(r.reason_codes)} for r in sr.results]})
                st.success(f"{sr.counts}  -> {out}")
    with c2:
        from bms_core.adapters import shared_sessions
        sessions = shared_sessions()
        mode = f"shared MATLAB session {sessions[0]} (fast)" if sessions else "matlab -batch (~40-80 s each; start MATLAB and run matlab.engine.shareEngine('BMS_SILS') to speed up)"
        st.subheader(f"Closed loop ({len(tier_b)} scenarios)")
        st.caption(f"engine: {mode}")
        runner = get_runner()
        if st.button("Stop private MATLAB engine (if one was started by this app)"):
            from bms_core.adapters import shutdown_engine
            st.info(shutdown_engine())
        if st.button("Queue closed-loop selection", disabled=not tier_b or params is None):
            desc = json.loads(d["desc"].read_text(encoding="utf-8"))
            for s in tier_b:
                spec = ScenarioSpec.from_dict(s.to_dict())
                spec.pack = _pack_section(st.session_state.pack)
                runner.submit(spec, st.session_state.reqset_path, desc, params, ROOT / "runs")
            st.success(f"{len(tier_b)} job(s) queued")

    @st.fragment(run_every=2)
    def _jobs():
        runner = get_runner()
        if not runner.jobs:
            st.caption("no closed-loop jobs yet")
            return
        rows = []
        for j in runner.jobs:
            v = j["record"]["results"]["verdict"] if j["record"] else ""
            rows.append({"job": j["id"], "status": j["status"], "verdict": BADGE.get(v, v), "run": j["out_dir"].name if j["out_dir"] else "",
                         "error": j["error"]})
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        active = [j for j in runner.jobs if j["status"] in ("QUEUED", "RUNNING")]
        if active and st.button("Cancel active jobs"):
            for j in active:
                runner.cancel(j["id"])

    _jobs()
    if st.session_state.suite_results:
        last = st.session_state.suite_results[-1]
        st.subheader("Last Tier A suite")
        st.dataframe(pd.DataFrame(last["rows"]), hide_index=True, use_container_width=True)


def page_results() -> None:
    st.header("⑥ Results")
    runs = _run_dirs()
    if not runs:
        st.info("no runs yet")
        return
    names = [r.name for r in runs]
    pick = st.selectbox("Run", names)
    run_dir = runs[names.index(pick)]
    rec = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8-sig"))
    v = rec["results"]["verdict"]
    st.subheader(f"{BADGE.get(v, v)}  {rec['scenario']['id']}  (tier {rec['tier']})")
    st.caption(f"verifies {', '.join(rec['scenario'].get('verifies', []))} · expect {rec['scenario'].get('expect')} · "
               f"basis {', '.join(rec['results'].get('basis', []))} · {rec.get('created_utc', '')}")
    rs_ctx = reqset_context(Path(st.session_state.reqset_path))
    png = plot_run(run_dir, rec, rs_ctx)
    if png:
        st.image(f"data:image/png;base64,{png}", use_container_width=True)
    st.dataframe(pd.DataFrame([{"check": c["check_id"], "requirement": c["req_id"], "verdict": BADGE.get(c["verdict"], c["verdict"]),
                                "reason": c["reason_code"], "detail": c.get("reason", ""), "expected": json.dumps(c.get("expected"), default=str)[:120],
                                "measured": json.dumps(c.get("measured"), default=str)[:120]} for c in rec["results"]["checks"]]),
                 hide_index=True, use_container_width=True)
    # engine run information (result.json from 2026-11-02 on; absent in older records), never a verdict
    from bms_core.adapters import engine_notes
    notes = engine_notes(rec.get("engine"))
    if notes["hyst_ignored"]:
        st.caption(f"Initial hysteresis state ignored: the job sets pack.initial_hysteresis_state, but cell stage "
                   f"{(rec.get('engine') or {}).get('cell_stage', '?')} has no hysteresis model (no effect on the plant).")
    if notes["warnings"]:
        with st.expander(f"Engine warnings ({len(notes['warnings'])}, run information, not verdicts)"):
            st.text("\n".join(notes["warnings"]))
    cov = (rec.get("engine") or {}).get("coverage")
    if cov and cov.get("status") == "ok":
        from bms_core.report.render import coverage_rows
        st.dataframe(pd.DataFrame(coverage_rows(cov)), hide_index=True, use_container_width=True)
    with st.expander("Provenance (run_record.json)"):
        st.json({k: rec[k] for k in ("dut", "reqset", "harness", "engine") if k in rec}, expanded=False)
    if st.session_state.suite_results:
        st.subheader("Tier A suites of this session")
        for sr in st.session_state.suite_results:
            st.write(f"`{sr['path']}` · {sr['counts']}")


def page_report() -> None:
    st.header("⑦ Report")
    st.caption("Self-contained HTML: requirement table, traceability, suite tables, run plots, kill matrix, limitations, standards evidence map.")
    runs = _run_dirs()
    n_runs = st.slider("Most recent runs to include", 0, max(len(runs), 1), min(len(runs), 8))
    suites = [Path(s["path"]) for s in st.session_state.suite_results]
    latest_suite = latest_suite_file(ROOT / "runs")       # by created_utc (as report --latest), not by folder name
    use_latest = st.checkbox("Also include the latest command-line suite", value=not suites and bool(latest_suite))
    if use_latest and latest_suite:
        suites.append(latest_suite)
    kill = ROOT / "reports" / "kill_matrix.json"
    if st.button("Build report"):
        out = ROOT / "reports" / f"report_ui_{datetime.now().strftime('%Y%m%d-%H%M%S')}.html"
        with st.spinner("rendering..."):
            build_report(out=out, suites=suites, runs=runs[:n_runs], kill_matrix=kill if kill.exists() else None,
                         reqset=st.session_state.reqset_path, title="BMS SILS verification report")
        html = out.read_text(encoding="utf-8")
        st.success(f"{out} ({len(html) // 1024} kB)")
        st.download_button("Download HTML", html, file_name=out.name, mime="text/html")
        components.html(html, height=900, scrolling=True)


# ----------------------------------------------------------------------------- main
_init_state()
st.sidebar.title("🔋 BMS SILS")
st.sidebar.caption("requirement-based SIL verification of BMS protection software")
page = st.sidebar.radio("Page", PAGES, label_visibility="collapsed")
st.sidebar.markdown("---")
st.sidebar.write(f"**Requirement set:** {Path(st.session_state.reqset_path).stem}")
st.sidebar.write(f"**DUT:** {st.session_state.dut_choice.split(' (')[0]}")
st.sidebar.write(f"**Pack:** {st.session_state.pack['ns']}S{st.session_state.pack['np']}P @ {st.session_state.pack['temperature_c']:g} °C")
st.sidebar.write(f"**Selected scenarios:** {len(st.session_state.selected_specs)}")
{PAGES[0]: page_pack, PAGES[1]: page_firmware, PAGES[2]: page_requirements, PAGES[3]: page_scenarios,
 PAGES[4]: page_run, PAGES[5]: page_results, PAGES[6]: page_report}[page]()
